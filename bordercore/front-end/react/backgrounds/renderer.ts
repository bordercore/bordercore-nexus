import { fragmentShader, vertexShader } from "./shaders";

// Bound GPU work independently of display density; a decorative blurred field
// gains little from native 4K resolution. Render at at most 30 fps.
const MAX_PIXELS = 1_000_000;
const FRAME_MS = 1000 / 30;

export function createAuroraRenderer(
  canvas: HTMLCanvasElement,
  palette: HTMLElement,
  stars: boolean
): () => void {
  const gl = canvas.getContext("webgl", {
    alpha: true,
    antialias: false,
    depth: false,
    powerPreference: "low-power",
  });
  if (!gl) return () => {};

  let program: WebGLProgram | null = null;
  let buffer: WebGLBuffer | null = null;
  let shaders: WebGLShader[] = [];
  let frame = 0;
  let previous = 0;
  let elapsed = 0;
  let lost = false;
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const uniforms = new Map<string, WebGLUniformLocation | null>();
  const location = (name: string) => uniforms.get(name) ?? null;

  const release = () => {
    if (buffer) gl.deleteBuffer(buffer);
    if (program) gl.deleteProgram(program);
    shaders.forEach(shader => gl.deleteShader(shader));
    buffer = null;
    program = null;
    shaders = [];
    uniforms.clear();
  };

  const init = () => {
    try {
      const compile = (type: number, source: string) => {
        const shader = gl.createShader(type);
        if (!shader) throw new Error("Shader allocation failed");
        shaders.push(shader);
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
          throw new Error("Shader compilation failed");
        }
        return shader;
      };
      program = gl.createProgram();
      if (!program) throw new Error("Program allocation failed");
      gl.attachShader(program, compile(gl.VERTEX_SHADER, vertexShader));
      gl.attachShader(program, compile(gl.FRAGMENT_SHADER, fragmentShader));
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error("Link failed");
      gl.useProgram(program);
      buffer = gl.createBuffer();
      if (!buffer) throw new Error("Buffer allocation failed");
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(
        gl.ARRAY_BUFFER,
        new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]),
        gl.STATIC_DRAW
      );
      const position = gl.getAttribLocation(program, "aPosition");
      gl.enableVertexAttribArray(position);
      gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
      for (const name of [
        "uResolution",
        "uTime",
        "uStars",
        "uBase",
        "uPrimary",
        "uSecondary",
        "uHighlight",
      ]) {
        uniforms.set(name, gl.getUniformLocation(program, name));
      }
      gl.uniform1f(location("uStars"), stars ? 1 : 0);
      return true;
    } catch {
      // Leave the theme-aware CSS fallback visible if WebGL is unavailable.
      release();
      return false;
    }
  };

  const draw = () => {
    if (!program || lost || document.hidden) return;
    gl.uniform1f(location("uTime"), motion.matches ? 0 : elapsed);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
  };

  const resize = () => {
    if (!program || lost) return;
    const { width, height } = canvas.getBoundingClientRect();
    const scale = Math.min(
      window.devicePixelRatio || 1,
      1.25,
      Math.sqrt(MAX_PIXELS / Math.max(1, width * height))
    );
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(location("uResolution"), canvas.width, canvas.height);
    draw();
  };

  const updateColors = () => {
    if (!program || lost) return;
    // Canvas resolves CSS Color 4 values as well as rgb(), so theme tokens can
    // stay in any supported CSS color space without a fragile string parser.
    const sample = document.createElement("canvas");
    sample.width = sample.height = 1;
    const ctx = sample.getContext("2d", { willReadFrequently: true });
    if (!ctx) return;
    ["uBase", "uPrimary", "uSecondary", "uHighlight"].forEach((name, index) => {
      ctx.fillStyle = getComputedStyle(palette.children[index]).color;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
      gl.uniform3f(location(name), r / 255, g / 255, b / 255);
    });
    draw();
  };

  const tick = (now: number) => {
    if (document.hidden || motion.matches || lost || !program) return;
    if (!previous) previous = now;
    const delta = now - previous;
    if (delta >= FRAME_MS) {
      elapsed += Math.min(delta, 100) / 1000;
      previous = now;
      draw();
    }
    frame = requestAnimationFrame(tick);
  };

  const schedule = () => {
    cancelAnimationFrame(frame);
    previous = 0;
    if (!program || lost || document.hidden) return;
    draw();
    if (!motion.matches) frame = requestAnimationFrame(tick);
  };
  const onLost = (event: Event) => {
    event.preventDefault();
    lost = true;
    cancelAnimationFrame(frame);
  };
  const onRestored = () => {
    lost = false;
    release();
    if (init()) {
      updateColors();
      resize();
      schedule();
    }
  };

  if (!init()) return () => {};
  updateColors();
  resize();
  schedule();
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  const themeObserver = new MutationObserver(updateColors);
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["color-mode"],
  });
  document.addEventListener("visibilitychange", schedule);
  motion.addEventListener("change", schedule);
  canvas.addEventListener("webglcontextlost", onLost);
  canvas.addEventListener("webglcontextrestored", onRestored);

  return () => {
    cancelAnimationFrame(frame);
    observer.disconnect();
    themeObserver.disconnect();
    document.removeEventListener("visibilitychange", schedule);
    motion.removeEventListener("change", schedule);
    canvas.removeEventListener("webglcontextlost", onLost);
    canvas.removeEventListener("webglcontextrestored", onRestored);
    release();
    gl.clear(gl.COLOR_BUFFER_BIT);
  };
}
