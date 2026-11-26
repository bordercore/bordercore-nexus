// Original procedural approximation of layered aurora light and refractive
// folds. One fullscreen pass; no hosted scene, textures or pointer uniforms.
export const vertexShader = `
attribute vec2 aPosition;
varying vec2 vUv;
void main() {
  vUv = aPosition * 0.5 + 0.5;
  gl_Position = vec4(aPosition, 0.0, 1.0);
}`;

export const fragmentShader = `
precision highp float;
varying vec2 vUv;
uniform vec2 uResolution;
uniform float uTime;
uniform float uStars;
uniform vec3 uBase;
uniform vec3 uPrimary;
uniform vec3 uSecondary;
uniform vec3 uHighlight;

float hash(vec2 p) {
  return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float stars(vec2 uv, float scale) {
  vec2 grid = uv * scale + vec2(0.0, uTime * 0.025);
  vec2 cell = floor(grid);
  vec2 local = fract(grid);
  vec2 center = vec2(hash(cell), hash(cell + 17.0)) * 0.7 + 0.15;
  float seed = hash(cell + 43.0);
  float point = exp(-length(local - center) * 110.0);
  float twinkle = 0.65 + 0.35 * sin(uTime * 0.65 + seed * 30.0);
  return point * twinkle * step(0.72, seed);
}

void main() {
  vec2 uv = vUv;
  float aspect = uResolution.x / uResolution.y;
  vec2 p = (uv - 0.5) * vec2(aspect, 1.0);
  float t = uTime * 0.12;

  // A slowly rotating warp acts like a curved lens across the light field.
  float angle = 0.22 * sin(t * 0.37);
  mat2 rotation = mat2(cos(angle), -sin(angle), sin(angle), cos(angle));
  vec2 q = rotation * p;
  q += 0.14 * vec2(sin(q.y * 4.0 + t), cos(q.x * 3.0 - t * 0.7));
  vec3 light = vec3(0.0);
  for (int i = 0; i < 12; i++) {
    float f = float(i) / 11.0;
    vec2 w = q;
    w.x += 0.10 * sin(w.y * 6.0 + t * 0.8 + f * 3.0);
    w.y += 0.08 * sin(w.x * 5.0 - t * 0.5 + f * 2.0);
    float radius = 0.38 + f * 0.065;
    float arc = abs(length(w * vec2(0.85, 1.15)) - radius);
    float glow = 0.0016 / (arc * arc + 0.0025);
    float fold = 0.4 + 0.6 * pow(0.5 + 0.5 * sin(atan(w.y, w.x) * 3.0 + t + f), 2.0);
    light += mix(uPrimary, uSecondary, f) * glow * fold / 12.0;
  }

  float horizon = exp(-pow((uv.y + 0.09) / 0.16, 2.0))
    * exp(-pow((uv.x - 0.5) * 2.5, 2.0));
  float haze = exp(-length(p - vec2(0.0, -0.4)) * 2.4);
  vec3 color = mix(uBase, uPrimary, haze * 0.09);
  color = mix(color, light / max(0.15, max(light.r, max(light.g, light.b))),
    clamp(length(light) * 0.85, 0.0, 0.62));
  color = mix(color, uPrimary, horizon * 0.48);
  float core = exp(-pow((uv.y + 0.035) / 0.055, 2.0))
    * exp(-pow((uv.x - 0.5) * 5.0, 2.0));
  color = mix(color, uHighlight, core * 0.75);
  float points = stars(uv * vec2(aspect, 1.0), 34.0)
    + stars(uv * vec2(aspect, 1.0) + 7.3, 51.0) * 0.5;
  color = mix(color, uHighlight, clamp(points * uStars * 0.38, 0.0, 0.5));
  // Subtle dithering prevents bands in the broad, nearly-black gradients.
  color += (hash(gl_FragCoord.xy) - 0.5) / 255.0;
  gl_FragColor = vec4(color, 1.0);
}`;
