/* Real browser/editor/API rehearsal. Requires Playwright and an owned sandbox. */
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");

async function main() {
  const directory = process.argv[2];
  const read = name => JSON.parse(fs.readFileSync(path.join(directory, name), "utf8"));
  const { origin, source_sha256 } = read("ready.json");
  const parsed = new URL(origin);
  assert.equal(parsed.hostname, "127.0.0.1");
  assert.equal(parsed.protocol, "http:");
  assert.equal(parsed.origin, origin);
  const credentials = read("credentials.json");
  const api = async (route, method = "GET", body) => {
    assert.ok(route.startsWith("/api/blobs/") || route === "/__sandbox__/");
    const response = await fetch(origin + route, { method, redirect: "error", headers: {
      Authorization: `Token ${credentials.token}`, "Content-Type": "application/json",
    }, body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: response.status, body: await response.json() };
  };
  const health = (await api("/__sandbox__/")).body;
  assert.equal(health.environment, "disposable-local-document-api");
  assert.equal(health.source_sha256, source_sha256);
  assert.equal(health.frontend, "real-built-assets");
  assert.equal(health.browser_sha256, read("browser-manifest.json").browser_sha256);
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, serviceWorkers: "block" });
  const blocked = new Set(), errors = [];
  await context.route("**/*", route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    blocked.add(route.request().url());
    return route.abort();
  });
  await context.addCookies([{ name: "sessionid", value: credentials.sessionid, url: origin, httpOnly: true, sameSite: "Lax" }]);
  const page = await context.newPage();
  page.on("pageerror", error => errors.push(error.message));
  const checks = [];
  try {
    // Bootstrap Django's real CSRF cookie alongside our sandbox login session.
    await page.goto(origin + "/__sandbox__/");
    const created = await api("/api/blobs/", "POST", {
      name: "[SANDBOX] Browser conflict rehearsal", content_format: "org", is_note: true,
      content: "\n#+TITLE: Browser rehearsal\n\n* Shared base\n  Original paragraph.  \n\n",
    });
    assert.equal(created.status, 201);
    const uuid = created.body.uuid, endpoint = `/api/blobs/${uuid}/`;
    const editorURL = `${origin}/blob/${uuid}/update/`;
    const editor = page.getByRole("textbox", { name: "Document content", exact: true });
    const save = () => page.keyboard.press("Control+s");
    const post = () => page.waitForResponse(r => r.url() === editorURL && r.request().method() === "POST");
    const load = async () => {
      const response = await page.goto(editorURL);
      assert.equal(response.status(), 200, (await page.content()).slice(-2500));
      await editor.waitFor();
    };
    await load();
    const base = await editor.inputValue();
    assert.equal(base, created.body.content);
    const draft = base + "\n* Browser edit\nKeep this browser paragraph.\n";
    await editor.fill(draft);
    await page.getByRole("button", { name: "Preview source", exact: true }).click();
    await page.getByRole("region", { name: "Document preview" }).getByRole("heading", { name: "Browser edit", exact: true }).waitFor();
    assert.equal((await api(endpoint)).body.revision, created.body.revision);
    checks.push("real Org preview renders unsaved draft without creating a revision");
    const remote = base + "\n* AI edit\nKeep this API paragraph.\n";
    const ai = await api(endpoint, "PATCH", { content: remote, expected_revision: created.body.revision });
    assert.equal(ai.status, 200);
    let pending = post();
    await save();
    assert.equal((await pending).status(), 409);
    await page.getByRole("textbox", { name: "Current server content", exact: true }).waitFor();
    assert.equal(await editor.inputValue(), draft);
    assert.equal(await page.getByRole("textbox", { name: "Current server content", exact: true }).inputValue(), remote);
    checks.push("real browser POST rejected stale revision; both drafts preserved");
    await page.getByRole("button", { name: "I have merged these changes" }).waitFor({ state: "visible" });
    await page.waitForFunction(() => !document.querySelector('[aria-label="Document content"]').disabled);
    for (const theme of ["dark", "light", "cyberpunk"]) {
      await page.evaluate(theme => document.documentElement.setAttribute("color-mode", theme), theme);
      await page.waitForTimeout(700); // Let the real theme transition finish before visual evidence.
      await page.screenshot({ path: path.join(directory, `conflict-${theme}.png`), fullPage: true });
    }
    await page.getByTitle("Collapse sidebar", { exact: true }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(700);
    await page.screenshot({ path: path.join(directory, "conflict-mobile.png"), fullPage: true });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.getByTitle("Expand sidebar", { exact: true }).click();
    // A second API writer invalidates the reviewed comparison too.
    const second = remote + "\nSecond API edit during review.\n";
    assert.equal((await api(endpoint, "PATCH", { content: second, expected_revision: ai.body.revision })).status, 200);
    await editor.fill(draft + remote.slice(base.length));
    await page.getByRole("button", { name: "I have merged these changes" }).click();
    pending = post(); await save();
    assert.equal((await pending).status(), 409);
    await page.waitForFunction(expected => document.querySelector('[aria-label="Current server content"]')?.value === expected, second);
    checks.push("second API edit during conflict review rejected stale acknowledgement");
    const merged = draft + second.slice(base.length);
    await editor.fill(merged);
    await page.getByRole("button", { name: "I have merged these changes" }).click();
    pending = post(); await save();
    assert.equal((await pending).status(), 200);
    await page.waitForURL(`${origin}/blob/${uuid}/`);
    assert.equal((await api(endpoint)).body.content, merged);
    await page.getByRole("heading", { name: "Browser edit", exact: true }).waitFor();
    checks.push("reviewed merge saved both writers and rendered real Org detail page");
    await page.screenshot({ path: path.join(directory, "org-detail.png"), fullPage: true });
    // Extensions may set the native value without firing a React input event.
    await load();
    const external = merged + "\n* External editor\nValue-only textarea update.\n";
    await editor.evaluate((element, value) => { element.value = value; }, external);
    pending = post(); await save();
    assert.equal((await pending).status(), 200);
    await page.waitForURL(`${origin}/blob/${uuid}/`);
    assert.equal((await api(endpoint)).body.content, external);
    checks.push("GhostText-style value-only textarea mutation saved exact Org source");
    // Hold a successful response while the user keeps typing.
    await load();
    const submitted = external + "\nSubmitted before more typing.\n";
    const newer = submitted + "Still unsaved, typed during request.\n";
    let release, intercepted;
    const received = new Promise(resolve => { intercepted = resolve; });
    const hold = new Promise(resolve => { release = resolve; });
    await page.route(editorURL, async route => {
      if (route.request().method() !== "POST") return route.continue();
      const response = await route.fetch();
      intercepted(); await hold; await route.fulfill({ response });
    });
    await editor.fill(submitted); await save(); await received;
    await editor.fill(newer); release();
    await page.getByText("Saved the submitted version. Your newer edits are still unsaved.").waitFor();
    assert.equal(page.url(), editorURL);
    assert.equal(await editor.inputValue(), newer);
    assert.equal((await api(endpoint)).body.content, submitted);
    await page.unroute(editorURL);
    pending = post(); await save();
    assert.equal((await pending).status(), 200);
    await page.waitForURL(`${origin}/blob/${uuid}/`);
    assert.equal((await api(endpoint)).body.content, newer);
    checks.push("typing during successful save stayed unsaved locally, then saved using returned revision");
    // A real form POST without CSRF must still fail.
    const csrf = await fetch(editorURL, { method: "POST", redirect: "manual", headers: {
      Cookie: `sessionid=${credentials.sessionid}`, "Content-Type": "application/x-www-form-urlencoded",
    }, body: "expected_revision=1" });
    assert.equal(csrf.status, 403);
    assert.equal((await fetch(origin + "/__admin/")).status, 404);
    checks.push("CSRF enforcement and unrelated-route rejection remain active");
    assert.deepEqual(errors, []);
    const report = { health, uuid, checks, page_errors: errors,
      blocked_external_requests: [...blocked], ghosttext_scope: "DOM compatibility; extension bridge tested separately" };
    fs.writeFileSync(path.join(directory, "browser-rehearsal.json"), JSON.stringify(report, null, 2), { mode: 0o600, flag: "wx" });
    console.log(JSON.stringify({ passed: checks.length, report: path.join(directory, "browser-rehearsal.json") }));
  } catch (error) {
    await page.screenshot({ path: path.join(directory, "browser-failure.png"), fullPage: true });
    console.error("Browser errors:", errors);
    throw error;
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
