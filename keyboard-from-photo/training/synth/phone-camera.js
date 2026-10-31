// What a phone does to the light between the scene and the JPEG (look v2): the lens (distortion,
// lateral colour, vignetting, depth of field), the hand (motion blur), the sensor (shot and read
// noise, luma and chroma), auto exposure and white balance, the tone curve, sharpening, and the
// reader's letterbox. The scene is drawn into a linear HDR target at SS times the photo's size with
// its depth; contact shadows (screen-space ambient occlusion) are laid on there, then each pass
// below runs once on a full-screen triangle. Every setting comes from the caller's seeded draw.
//
// The lens moves pixels, so the mask goes through the same warp (warpMask) and the case top's
// corners through its inverse (unwarp): photo, mask and corners stay in register.

import * as THREE from "three";

export const SS = 2;                                     // supersampling: drawn at 2x, averaged down
export const GREY = 128 / 255;                           // the letterbox's fill, as the reader pads a photo

const VERT = "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }";

// Shared GLSL: the lens warp (an output point -> where the lens took it from) and a seeded hash.
const COMMON = `
varying vec2 vUv;
uniform vec2 lens;        // radial distortion k1, k2 (k1 > 0 barrel, < 0 pincushion)
uniform float lensScale;  // keeps a barrel lens's corners inside the drawn frame
uniform float aspect;
uniform float seed;
vec2 centred(vec2 uv) { return (uv - 0.5) * vec2(aspect, 1.0) / (0.5 * sqrt(aspect * aspect + 1.0)); }
vec2 warp(vec2 uv, float extra) {
  vec2 q = centred(uv);
  float r2 = dot(q, q);
  q *= lensScale * (1.0 + lens.x * r2 + lens.y * r2 * r2) * (1.0 + extra * r2);
  return q * (0.5 * sqrt(aspect * aspect + 1.0)) / vec2(aspect, 1.0) + 0.5;
}
float hash(vec2 p, float s) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031 + fract(s * 0.618034) * 17.0);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}
float gauss(vec2 p, float s) { return sqrt(-2.0 * log(max(hash(p, s), 1e-6))) * cos(6.2831853 * hash(p + 17.0, s + 3.0)); }
`;

// Contact shadows: ambient occlusion from the depth buffer (keys into the case, the board onto the desk).
const AO = COMMON + `
uniform sampler2D tColour, tDepth;
uniform mat4 proj, projInv;
uniform vec2 texel;
uniform float radius, strength;
vec3 viewPos(vec2 uv) {
  vec4 p = projInv * vec4(uv * 2.0 - 1.0, texture2D(tDepth, uv).x * 2.0 - 1.0, 1.0);
  return p.xyz / p.w;
}
void main() {
  vec4 c = texture2D(tColour, vUv);
  float d = texture2D(tDepth, vUv).x;
  if (d >= 1.0 || strength <= 0.0) { gl_FragColor = c; return; }
  vec3 p = viewPos(vUv);
  vec3 dx = viewPos(vUv + vec2(texel.x, 0.0)) - p, dy = viewPos(vUv + vec2(0.0, texel.y)) - p;
  vec3 ex = p - viewPos(vUv - vec2(texel.x, 0.0)), ey = p - viewPos(vUv - vec2(0.0, texel.y));
  if (length(ex) < length(dx)) dx = ex;                 // the flatter side, so edges keep their normal
  if (length(ey) < length(dy)) dy = ey;
  vec3 n = normalize(cross(dx, dy));
  vec3 t = normalize(abs(n.y) < 0.99 ? cross(n, vec3(0.0, 1.0, 0.0)) : cross(n, vec3(1.0, 0.0, 0.0)));
  vec3 b = cross(n, t);
  float occ = 0.0, turn = hash(gl_FragCoord.xy, seed);   // one turn per pixel over a fixed set: little noise
  for (int i = 0; i < 24; i++) {
    float f = (float(i) + 0.5) / 24.0;
    float h1 = fract(turn + float(i) * 0.618034), h2 = fract(f + turn * 0.37);
    float phi = 6.2831853 * h1, st = sqrt(h2);
    vec3 dir = t * cos(phi) * st + b * sin(phi) * st + n * sqrt(1.0 - h2);
    vec3 s = p + dir * radius * mix(0.15, 1.0, f * f);
    vec4 q = proj * vec4(s, 1.0);
    vec2 suv = q.xy / q.w * 0.5 + 0.5;
    float sz = viewPos(suv).z;
    occ += step(s.z + 0.0004, sz) * smoothstep(0.0, 1.0, radius / max(abs(p.z - sz), 1e-5));
  }
  gl_FragColor = vec4(c.rgb * mix(1.0, 1.0 - occ / 24.0, strength), c.a);
}`;

// Auto exposure's meter: the frame averaged into 16 x 16 cells (read back by the caller).
const METER = `
varying vec2 vUv;
uniform sampler2D tColour;
void main() {
  vec3 s = vec3(0.0);
  for (int j = 0; j < 4; j++) for (int i = 0; i < 4; i++) s += texture2D(tColour, vUv + (vec2(float(i), float(j)) - 1.5) / 64.0).rgb;
  gl_FragColor = vec4(s / 16.0, 1.0);
}`;

// The lens and the hand: warp, lateral colour, depth of field and motion blur gathered together, vignetting.
const OPTICS = COMMON + `
uniform sampler2D tColour, tDepth;
uniform vec2 texel, motion;          // motion: the blur's length and direction, in drawn pixels
uniform float near, far, focus, aperture, fringe, vignette;
float coc(vec2 uv) {                 // the circle of confusion's radius in drawn pixels (thin lens)
  float z = texture2D(tDepth, uv).x * 2.0 - 1.0;
  float dist = 2.0 * near * far / (far + near - z * (far - near));
  return min(aperture * abs(1.0 - focus / dist), 28.0);
}
void main() {
  vec2 g = warp(vUv, 0.0), r = warp(vUv, fringe), b = warp(vUv, -fringe);
  float c0 = coc(g);
  float a0 = hash(gl_FragCoord.xy, seed) * 6.2831853, m0 = hash(gl_FragCoord.xy, seed + 9.0);
  vec3 sum = vec3(0.0);
  float total = 0.0;
  for (int i = 0; i < 32; i++) {
    float f = (float(i) + 0.5) / 32.0;
    float ang = a0 + float(i) * 2.3999632;
    vec2 disc = vec2(cos(ang), sin(ang)) * sqrt(f) * c0;
    vec2 off = (disc + motion * (fract(m0 + float(i) * 0.618034) - 0.5)) * texel;
    float w = clamp(coc(g + off) - length(disc) + 1.0, 0.0, 1.0);   // a sharp point far off does not bleed in
    w = i == 0 ? 1.0 : w;
    sum += w * vec3(texture2D(tColour, r + off).r, texture2D(tColour, g + off).g, texture2D(tColour, b + off).b);
    total += w;
  }
  vec2 q = centred(vUv);
  float v = max(0.0, 1.0 - vignette * dot(q, q));
  gl_FragColor = vec4(sum / total * v * v, 1.0);
}`;

// The sensor and the phone's processing: averaged down from SS, exposure, white balance, noise,
// the ACES curve (as three.js draws it), sRGB, the phone's own contrast and saturation.
const SENSOR = COMMON + `
uniform sampler2D tColour;
uniform float exposure, chroma, blotch, contrast, saturation;
uniform vec3 balance;
uniform vec2 noise;                  // shot (per unit of signal) and read noise variance
vec3 aces(vec3 c) {
  const mat3 IN = mat3(vec3(0.59719, 0.07600, 0.02840), vec3(0.35458, 0.90834, 0.13383), vec3(0.04823, 0.01566, 0.83777));
  const mat3 OUT = mat3(vec3(1.60475, -0.10208, -0.00327), vec3(-0.53108, 1.10813, -0.07276), vec3(-0.07367, -0.00605, 1.07602));
  c = IN * (c / 0.6);
  c = (c * (c + 0.0245786) - 0.000090537) / (c * (0.983729 * c + 0.4329510) + 0.238081);
  return clamp(OUT * c, 0.0, 1.0);
}
vec3 srgb(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
float smoothNoise(vec2 p, float s) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(gauss(i, s), gauss(i + vec2(1.0, 0.0), s), f.x), mix(gauss(i + vec2(0.0, 1.0), s), gauss(i + vec2(1.0, 1.0), s), f.x), f.y);
}
void main() {
  vec3 c = texture2D(tColour, vUv).rgb * exposure * balance;
  float y = max(dot(c, vec3(0.2126, 0.7152, 0.0722)), 0.0);
  float sigma = sqrt(noise.x * y + noise.y);
  vec2 p = gl_FragCoord.xy;
  c += sigma * gauss(p, seed);
  vec2 cb = vec2(smoothNoise(p / blotch, seed + 5.0), smoothNoise(p / blotch, seed + 11.0)) * sigma * chroma;
  c += vec3(cb.x, -0.3 * (cb.x + cb.y), cb.y);
  vec3 s = srgb(aces(max(c, 0.0)));
  float l = dot(s, vec3(0.2126, 0.7152, 0.0722));
  s = mix(vec3(l), s, saturation);
  gl_FragColor = vec4(clamp((s - 0.5) * contrast + 0.5, 0.0, 1.0), 1.0);
}`;

// Sharpening (an unsharp mask, as phones do) and the letterbox round the photo.
const FINISH = `
uniform sampler2D tColour;
uniform vec2 texel;
uniform vec4 frame;                  // the photo inside the square: x, y (from the bottom), width, height
uniform float amount;
void main() {
  vec2 p = gl_FragCoord.xy - frame.xy;
  if (p.x < 0.0 || p.y < 0.0 || p.x > frame.z || p.y > frame.w) { gl_FragColor = vec4(vec3(${GREY}), 1.0); return; }
  vec2 uv = p / frame.zw;
  vec3 c = texture2D(tColour, uv).rgb;
  vec3 blur = 0.25 * c;
  for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    if (i == 0 && j == 0) continue;
    blur += texture2D(tColour, uv + vec2(float(i), float(j)) * texel).rgb * ((i == 0 || j == 0) ? 0.125 : 0.0625);
  }
  gl_FragColor = vec4(clamp(c + amount * (c - blur), 0.0, 1.0), 1.0);
}`;

// The mask through the same lens, averaged down from SS, in the same letterbox (black round it).
const MASK = COMMON + `
uniform sampler2D tMask;
uniform vec4 frame;
void main() {
  vec2 p = gl_FragCoord.xy - frame.xy;
  if (p.x < 0.0 || p.y < 0.0 || p.x > frame.z || p.y > frame.w) { gl_FragColor = vec4(0.0, 0.0, 0.0, 1.0); return; }
  gl_FragColor = vec4(vec3(step(0.5, texture2D(tMask, warp(p / frame.zw, 0.0)).r)), 1.0);
}`;

export function createCamera(renderer) {
  const material = (fragmentShader, uniforms) => new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader, uniforms, depthTest: false, depthWrite: false, toneMapped: false });
  const u = (v) => ({ value: v });
  const lensUniforms = () => ({ lens: u(new THREE.Vector2()), lensScale: u(1), aspect: u(1), seed: u(0) });
  const passes = {
    ao: material(AO, { ...lensUniforms(), tColour: u(null), tDepth: u(null), proj: u(new THREE.Matrix4()), projInv: u(new THREE.Matrix4()), texel: u(new THREE.Vector2()), radius: u(0), strength: u(0) }),
    meter: material(METER, { tColour: u(null) }),
    optics: material(OPTICS, { ...lensUniforms(), tColour: u(null), tDepth: u(null), texel: u(new THREE.Vector2()), motion: u(new THREE.Vector2()), near: u(0), far: u(0), focus: u(1), aperture: u(0), fringe: u(0), vignette: u(0) }),
    sensor: material(SENSOR, { ...lensUniforms(), tColour: u(null), exposure: u(1), balance: u(new THREE.Vector3(1, 1, 1)), noise: u(new THREE.Vector2()), chroma: u(0), blotch: u(2), contrast: u(1), saturation: u(1) }),
    finish: material(FINISH, { tColour: u(null), texel: u(new THREE.Vector2()), frame: u(new THREE.Vector4()), amount: u(0) }),
    mask: material(MASK, { ...lensUniforms(), tMask: u(null), frame: u(new THREE.Vector4()) }),
  };
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), passes.ao);
  quad.frustumCulled = false;
  const post = new THREE.Scene().add(quad), flat = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const run = (pass, target, uniforms) => {
    Object.entries(uniforms).forEach(([k, v]) => { const slot = passes[pass].uniforms[k]; if (slot.value?.copy && typeof v === "object" && !v.isTexture) slot.value.copy(v); else slot.value = v; });
    quad.material = passes[pass];
    renderer.setRenderTarget(target);
    renderer.render(post, flat);
  };
  const target = (w, h, type, extra = {}) => new THREE.WebGLRenderTarget(w, h, { type, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, ...extra });

  // fx: the draw's settings (see scene.js). Returns the photo on the canvas and the mask's pixels.
  function photograph({ scene, camera, maskScene, size, W, H, fx, expose }) {
    const sw = W * SS, sh = H * SS, aspect = W / H;
    const lens = { lens: new THREE.Vector2(fx.k1, fx.k2), lensScale: 1 / Math.max(1, 1 + fx.k1 + fx.k2), aspect, seed: fx.seed };
    const drawn = target(sw, sh, THREE.HalfFloatType, { depthTexture: new THREE.DepthTexture(sw, sh) });
    const lit = target(sw, sh, THREE.HalfFloatType, { depthBuffer: false });
    const optics = target(sw, sh, THREE.HalfFloatType, { depthBuffer: false });
    const meter = target(16, 16, THREE.FloatType, { depthBuffer: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    const sensed = target(W, H, THREE.UnsignedByteType, { depthBuffer: false });
    const maskDrawn = target(sw, sh, THREE.UnsignedByteType);
    const maskOut = target(size, size, THREE.UnsignedByteType, { depthBuffer: false });
    const texel = new THREE.Vector2(1 / sw, 1 / sh);
    try {
      renderer.setRenderTarget(drawn);
      renderer.render(scene, camera);
      run("ao", lit, { ...lens, tColour: drawn.texture, tDepth: drawn.depthTexture, proj: camera.projectionMatrix, projInv: camera.projectionMatrixInverse, texel, radius: fx.aoRadius, strength: fx.aoStrength });
      run("meter", meter, { tColour: lit.texture });
      const cells = new Float32Array(16 * 16 * 4);
      renderer.readRenderTargetPixels(meter, 0, 0, 16, 16, cells);
      const { exposure, balance } = expose(cells);
      run("optics", optics, { ...lens, tColour: lit.texture, tDepth: drawn.depthTexture, texel, motion: new THREE.Vector2(fx.motion[0] * SS, fx.motion[1] * SS),
        near: camera.near, far: camera.far, focus: fx.focus, aperture: fx.aperture * SS, fringe: fx.fringe, vignette: fx.vignette });
      run("sensor", sensed, { ...lens, tColour: optics.texture, exposure, balance: new THREE.Vector3(...balance), noise: new THREE.Vector2(fx.shot, fx.read), chroma: fx.chroma, blotch: fx.blotch, contrast: fx.contrast, saturation: fx.saturation });
      const ox = Math.floor((size - W) / 2), oy = Math.floor((size - H) / 2);   // as the reader pads (Pillow paste at //2)
      const frame = new THREE.Vector4(ox, size - oy - H, W, H);
      run("finish", null, { tColour: sensed.texture, texel: new THREE.Vector2(1 / W, 1 / H), frame, amount: fx.sharpen });
      renderer.setRenderTarget(maskDrawn);
      maskScene();                                       // draws the mask scene into the current target
      run("mask", maskOut, { ...lens, tMask: maskDrawn.texture, frame });
      const pixels = new Uint8Array(size * size * 4);
      renderer.readRenderTargetPixels(maskOut, 0, 0, size, size, pixels);
      renderer.setRenderTarget(null);
      return { pixels, exposure, balance, frame: { ox, oy } };
    } finally {
      for (const t of [drawn, lit, optics, meter, sensed, maskDrawn, maskOut]) { t.depthTexture?.dispose(); t.dispose(); }
    }
  }

  // A point in the drawn (unwarped) frame, as uv with y up -> where it lands in the photo (the lens's inverse).
  function unwarp([u, v], fx, aspect) {
    const h = 0.5 * Math.hypot(aspect, 1), s = 1 / Math.max(1, 1 + fx.k1 + fx.k2);
    const tx = ((u - 0.5) * aspect) / h, ty = (v - 0.5) / h;
    let qx = tx, qy = ty;
    for (let i = 0; i < 20; i++) {
      const r2 = qx * qx + qy * qy, f = s * (1 + fx.k1 * r2 + fx.k2 * r2 * r2);
      qx = tx / f; qy = ty / f;
    }
    return [(qx * h) / aspect + 0.5, qy * h + 0.5];
  }

  return { photograph, unwarp };
}
