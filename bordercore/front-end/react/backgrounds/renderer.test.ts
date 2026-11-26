import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createAuroraRenderer } from "./renderer";

let media: EventTarget & { matches: boolean };
let gl: Record<string, any>;
let observerDisconnect: ReturnType<typeof vi.fn>;
beforeEach(() => {
  media = Object.assign(new EventTarget(), { matches: false });
  vi.stubGlobal("matchMedia", () => media);
  vi.stubGlobal(
    "requestAnimationFrame",
    vi.fn(() => 42)
  );
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  observerDisconnect = vi.fn();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect = observerDisconnect;
    }
  );
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
  gl = new Proxy(
    {},
    {
      get(target: Record<string, any>, key: string) {
        if (!(key in target)) target[key] = vi.fn(() => ({}));
        return target[key];
      },
    }
  );
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
    (kind: string) =>
      (kind === "webgl"
        ? gl
        : {
            fillRect: vi.fn(),
            getImageData: () => ({ data: [20, 30, 40, 255] }),
          }) as any
  );
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
function setup() {
  const canvas = document.createElement("canvas");
  const palette = document.createElement("div");
  for (let i = 0; i < 4; i++) palette.appendChild(document.createElement("span"));
  const dispose = createAuroraRenderer(canvas, palette, true);
  return { canvas, dispose };
}
describe("aurora lifecycle", () => {
  it("renders once for reduced motion and responds to a changed OS preference", () => {
    media.matches = true;
    const { dispose } = setup();
    expect(gl.drawArrays).toHaveBeenCalled();
    expect(requestAnimationFrame).not.toHaveBeenCalled();
    media.matches = false;
    media.dispatchEvent(new Event("change"));
    expect(requestAnimationFrame).toHaveBeenCalledOnce();
    dispose();
  });
  it("pauses hidden tabs, resumes visible tabs and releases GPU resources", () => {
    const { dispose } = setup();
    vi.mocked(requestAnimationFrame).mockClear();
    vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(cancelAnimationFrame).toHaveBeenCalledWith(42);
    expect(requestAnimationFrame).not.toHaveBeenCalled();
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(requestAnimationFrame).toHaveBeenCalledOnce();
    dispose();
    expect(gl.deleteProgram).toHaveBeenCalledOnce();
    expect(gl.deleteBuffer).toHaveBeenCalledOnce();
    expect(gl.deleteShader).toHaveBeenCalledTimes(2);
    expect(observerDisconnect).toHaveBeenCalledOnce();
  });
  it("rebuilds after context loss and does not run a loop while lost", () => {
    const { canvas, dispose } = setup();
    vi.mocked(requestAnimationFrame).mockClear();
    const event = new Event("webglcontextlost", { cancelable: true });
    canvas.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    document.dispatchEvent(new Event("visibilitychange"));
    expect(requestAnimationFrame).not.toHaveBeenCalled();
    canvas.dispatchEvent(new Event("webglcontextrestored"));
    expect(gl.createProgram).toHaveBeenCalledTimes(2);
    expect(requestAnimationFrame).toHaveBeenCalledOnce();
    dispose();
  });
  it("leaves the CSS fallback with no loop when shaders fail", () => {
    gl.getShaderParameter.mockReturnValue(false);
    const { dispose } = setup();
    expect(requestAnimationFrame).not.toHaveBeenCalled();
    expect(gl.deleteShader).toHaveBeenCalledOnce();
    dispose();
  });
});
