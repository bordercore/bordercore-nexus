/* Exercise installed GhostText code + real atomic-chrome in fresh processes.
 * Arguments: sandbox directory, extension directory, atomic-chrome dir, websocket dir.
 * Only the copied manifest gains the exact sandbox origin permission. Activation
 * is scripted; toolbar clicks and personal browser/Emacs configurations are excluded.
 */
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const net = require("node:net");
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function freePort() {
  const server = net.createServer();
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;
  await new Promise(resolve => server.close(resolve));
  return port;
}
async function main() {
  const [sandboxDirectory, extensionSource, atomicDirectory, websocketDirectory] = process.argv.slice(2);
  const directory = fs.mkdtempSync(path.join(sandboxDirectory, "ghosttext-run-"));
  const read = name => JSON.parse(fs.readFileSync(path.join(directory, name), "utf8"));
  const readSandbox = name => JSON.parse(fs.readFileSync(path.join(sandboxDirectory, name), "utf8"));
  const { origin } = readSandbox("ready.json");
  assert.equal(new URL(origin).hostname, "127.0.0.1");
  assert.equal(new URL(origin).protocol, "http:");
  const credentials = readSandbox("credentials.json");
  const api = async (route, method = "GET", data) => {
    assert.ok(route.startsWith("/api/blobs/") || route === "/__sandbox__/");
    const r = await fetch(origin + route, { method, redirect: "error", signal: AbortSignal.timeout(15000), headers: {
      Authorization: `Token ${credentials.token}`, "Content-Type": "application/json",
    }, body: data === undefined ? undefined : JSON.stringify(data) });
    assert.ok(r.ok, `API status ${r.status}`); return r.json();
  };
  assert.equal((await api("/__sandbox__/")).environment, "disposable-local-document-api");
  const extension = path.join(directory, "ghosttext-extension");
  assert.ok(!fs.existsSync(extension), "Use a fresh sandbox for each GhostText run");
  fs.cpSync(extensionSource, extension, { recursive: true });
  const manifestPath = path.join(extension, "manifest.json");
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  manifest.host_permissions.push(origin + "/*");
  fs.writeFileSync(manifestPath, JSON.stringify(manifest));
  const httpPort = await freePort(), wsPort = await freePort();
  assert.notEqual(httpPort, wsPort);
  assert.ok(![4001, 64293].includes(httpPort) && ![4001, 64293].includes(wsPort));
  const log = fs.openSync(path.join(directory, "ghosttext-emacs.log"), "wx", 0o600);
  const emacs = spawn("emacs", ["--batch", "-Q", "-L", atomicDirectory, "-L", websocketDirectory,
    "-l", path.join(__dirname, "ghosttext-sandbox.el")], {
    env: { PATH: "/usr/bin:/bin", HOME: directory, LANG: "C.UTF-8", SANDBOX_GHOST_DIRECTORY: directory,
      SANDBOX_GHOST_HTTP_PORT: String(httpPort), SANDBOX_GHOST_WS_PORT: String(wsPort), SANDBOX_GHOST_ORIGIN: origin },
    stdio: ["ignore", log, log],
  });
  let context;
  try {
    for (let i = 0; !fs.existsSync(path.join(directory, "ghosttext-ready.json")); i++) {
      assert.ok(i < 200 && emacs.exitCode === null, "Isolated Emacs did not start; inspect its log");
      await sleep(50);
    }
    context = await chromium.launchPersistentContext(path.join(directory, "ghosttext-browser-profile"), {
      channel: "chromium", headless: true,
      args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
      viewport: { width: 1440, height: 1000 },
    });
    const blocked = new Set();
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin === origin || (url.hostname === "localhost" && url.port === String(httpPort)) || url.protocol === "chrome-extension:") return route.continue();
      blocked.add(url.href); return route.abort();
    });
    // Playwright intercepts extension service-worker WebSockets as well.
    await context.routeWebSocket("**/*", socket => {
      const url = new URL(socket.url());
      if (url.hostname === "localhost" && url.port === String(wsPort)) socket.connectToServer();
      else socket.close();
    });
    const worker = context.serviceWorkers()[0] || await context.waitForEvent("serviceworker");
    worker.on("console", message => console.log("GhostText:", message.text()));
    // Find this build's options module and use its real compressed storage codec.
    // Fail closed if the installed bundle changes rather than touching port 4001.
    const bundle = fs.readFileSync(path.join(extension, manifest.background.service_worker), "utf8");
    const optionsModule = bundle.match(/i\("([^"]+)",function\([^)]*\)\{[^}]*serverPort:4001/);
    assert.ok(optionsModule, "Installed GhostText options module not recognized");
    await worker.evaluate(async ({ moduleId, port }) => {
      const options = globalThis.parcelRequire94c2(moduleId).default;
      await options.set({ serverPort: port, notifyOnConnect: false });
      if ((await options.getAll()).serverPort !== port) throw Error("Isolated GhostText port not configured");
    }, { moduleId: optionsModule[1], port: httpPort });
    await context.addCookies([{ name: "sessionid", value: credentials.sessionid, url: origin, httpOnly: true, sameSite: "Lax" }]);
    const page = await context.newPage();
    page.on("console", message => {
      if (message.text().includes("GhostText:")) console.log(message.text());
    });
    await page.goto(origin + "/__sandbox__/");
    const base = "#+TITLE: GhostText rehearsal\n\n* Shared base\nOriginal Org source.\n";
    const document = await api("/api/blobs/", "POST", { name: "[SANDBOX] Real GhostText bridge", content: base, content_format: "org", is_note: true });
    const endpoint = `/api/blobs/${document.uuid}/`, editorURL = `${origin}/blob/${document.uuid}/update/`;
    await page.goto(editorURL);
    const editor = page.getByRole("textbox", { name: "Document content", exact: true });
    await editor.waitFor(); await editor.focus();
    await worker.evaluate(async url => {
      const tabs = await chrome.tabs.query({});
      const tab = tabs.find(tab => tab.url === url);
      if (!tab) throw Error("Sandbox tab missing");
      await chrome.scripting.insertCSS({ target: { tabId: tab.id }, files: ["ghost-text.css"] });
      await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["ghost-text.js"] });
      // The installed script activates itself after injection, as the toolbar does.
    }, editorURL);
    const ghostDraft = base + "\n* GhostText Emacs edit\nWritten in isolated Emacs Org mode.\n";
    await page.waitForFunction(text => document.querySelector('[aria-label="Document content"]')?.value === text, ghostDraft);
    assert.equal(read("ghosttext-emacs.json").major_mode, "org-mode");
    assert.equal(read("ghosttext-emacs.json").initial_source_sha256, crypto.createHash("sha256").update(base).digest("hex"));
    const remote = base + "\n* Concurrent AI edit\nWritten through the real REST API.\n";
    await api(endpoint, "PATCH", { content: remote, expected_revision: document.revision });
    let response = page.waitForResponse(r => r.url() === editorURL && r.request().method() === "POST");
    await page.keyboard.press("Control+s");
    assert.equal((await response).status(), 409);
    await page.getByRole("textbox", { name: "Current server content", exact: true }).waitFor();
    assert.equal(await editor.inputValue(), ghostDraft);
    const merged = ghostDraft + remote.slice(base.length);
    const temporary = path.join(directory, "ghosttext-command.tmp");
    fs.writeFileSync(temporary, JSON.stringify({ id: 1, text: merged }), { mode: 0o600 });
    fs.renameSync(temporary, path.join(directory, "ghosttext-command.json"));
    await page.waitForFunction(text => document.querySelector('[aria-label="Document content"]')?.value === text, merged);
    await page.getByRole("button", { name: "I have merged these changes" }).click();
    response = page.waitForResponse(r => r.url() === editorURL && r.request().method() === "POST");
    await page.keyboard.press("Control+s");
    assert.equal((await response).status(), 200);
    await page.waitForURL(`${origin}/blob/${document.uuid}/`);
    assert.equal((await api(endpoint)).content, merged);
    const report = { extension_version: manifest.version, uuid: document.uuid, emacs: read("ghosttext-emacs.json"),
      http_port: httpPort, websocket_port: wsPort, blocked_external_requests: [...blocked],
      checks: ["actual extension and atomic-chrome transferred Org source", "Emacs Org edit reached real browser textarea",
        "concurrent API edit rejected browser save with 409 and preserved Emacs draft", "merged Emacs draft saved both writers through browser"],
      limitations: ["scripted extension activation; toolbar shortcut not exercised", "isolated manifest grants sandbox origin only",
        "atomic-chrome frame display suppressed and hard-coded discovery port replaced in test process"] };
    fs.writeFileSync(path.join(directory, "ghosttext-rehearsal.json"), JSON.stringify(report, null, 2), { mode: 0o600, flag: "wx" });
    console.log(JSON.stringify({ passed: report.checks.length, report: path.join(directory, "ghosttext-rehearsal.json") }));
  } finally {
    if (context) await context.close();
    if (emacs.exitCode === null) {
      emacs.kill("SIGTERM");
      await new Promise(resolve => emacs.once("exit", resolve));
    }
    fs.closeSync(log);
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
