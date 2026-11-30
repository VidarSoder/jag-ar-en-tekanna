// The reader's convolutions on the GPU, through WebGPU compute shaders: the same graph and weights
// as reader-net.js (model.json, model.bin) and the same answer, in a fraction of the time. The
// shaders and the way passes are built are the mug part's (mug-from-photo/app/src/reading/
// cutout-gpu.js), copied here so each part stays whole: a convolution (any kernel, stride and
// groups, with its bias and activation; a 1×1 one 8 output channels a thread), squeeze-and-excitation, a residual add, a bilinear resize
// joined to the next skip connection, and each channel's mean. Every buffer and pass is made once;
// a run uploads the photo, sends all passes in one go and reads back the pooled features and the
// corner maps (the small heads run on the CPU, reader-net.js).
//
// createReaderGpu resolves to null where WebGPU is missing or fails to start; the caller then uses
// reader-net.js's own convolutions, which work everywhere.

const SHADERS = /* wgsl */ `
struct P { a: u32, b: u32, c: u32, d: u32, e: u32, f: u32, g: u32, h: u32, i: u32, j: u32, k: u32, l: u32, m: u32, n: u32, o: u32, q: u32 }
@group(0) @binding(0) var<uniform> p: P;
@group(0) @binding(1) var<storage, read> W: array<f32>;
@group(0) @binding(2) var<storage, read> A: array<f32>;
@group(0) @binding(3) var<storage, read> B: array<f32>;
@group(0) @binding(4) var<storage, read_write> Y: array<f32>;

// The error function by Abramowitz and Stegun 7.1.26 (error under 1.5e-7), for the exact GELU (RepViT's).
fn erf1(x: f32) -> f32 {
  let z = abs(x); let t = 1.0 / (1.0 + 0.3275911 * z);
  let y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * exp(-z * z);
  return select(y, -y, x < 0.0);
}
fn act(v: f32, kind: u32) -> f32 {
  if (kind == 1u) { return max(v, 0.0); }
  if (kind == 2u) { return v * clamp(v + 3.0, 0.0, 6.0) / 6.0; }
  if (kind == 3u) { return 0.5 * v * (1.0 + erf1(v * 0.70710678)); }
  return v;
}
fn index(id: vec3u) -> u32 { return id.x + id.y * 65535u * 64u; }

// a cin, b cout, c h, d w, e oh, f ow, g k, h stride, i pad, j groups, k act, l wOff, m bOff
@compute @workgroup_size(64) fn conv(@builtin(global_invocation_id) id: vec3u) {
  let n = p.e * p.f; let idx = index(id);
  if (idx >= p.b * n) { return; }
  let o = idx / n; let rest = idx % n; let y = rest / p.f; let x = rest % p.f;
  let cinPer = p.a / p.j; let g = o / (p.b / p.j);
  var acc = W[p.m + o];
  for (var ci = 0u; ci < cinPer; ci++) {
    let plane = (g * cinPer + ci) * p.c * p.d; let wBase = p.l + (o * cinPer + ci) * p.g * p.g;
    for (var ky = 0u; ky < p.g; ky++) {
      let iy = i32(y * p.h + ky) - i32(p.i);
      if (iy < 0 || iy >= i32(p.c)) { continue; }
      for (var kx = 0u; kx < p.g; kx++) {
        let ix = i32(x * p.h + kx) - i32(p.i);
        if (ix < 0 || ix >= i32(p.d)) { continue; }
        acc += W[wBase + ky * p.g + kx] * A[plane + u32(iy) * p.d + u32(ix)];
      }
    }
  }
  Y[idx] = act(acc, p.k);
}

// A 1×1 convolution (stride 1, no groups: most of a RepViT's work) for 8 output channels a thread, so each input
// value is read once for all 8; each output adds the same terms in the same order as conv. a cin, b cout, c pixels,
// k act, l wOff, m bOff.
@compute @workgroup_size(64) fn pointwise(@builtin(global_invocation_id) id: vec3u) {
  let idx = index(id); let groups = (p.b + 7u) / 8u;
  if (idx >= groups * p.c) { return; }
  let o0 = (idx / p.c) * 8u; let x = idx % p.c;
  var acc: array<f32, 8>;
  for (var j = 0u; j < 8u; j++) { acc[j] = W[p.m + min(o0 + j, p.b - 1u)]; }
  for (var ci = 0u; ci < p.a; ci++) {
    let v = A[ci * p.c + x];
    for (var j = 0u; j < 8u; j++) { acc[j] += W[p.l + min(o0 + j, p.b - 1u) * p.a + ci] * v; }
  }
  for (var j = 0u; j < 8u; j++) {
    if (o0 + j < p.b) { Y[(o0 + j) * p.c + x] = act(acc[j], p.k); }
  }
}

// Squeeze-and-excitation, in three passes over a tensor of a channels, b pixels each:
// the channel means; the two small layers to a scale per channel (c sq, d w1, e b1, f w2, g b2; h 1: a sigmoid
// gate, RepViT's, else MobileNetV3's hard sigmoid);
// then the tensor scaled in place.
@compute @workgroup_size(64) fn seMean(@builtin(global_invocation_id) id: vec3u) {
  let c = index(id);
  if (c >= p.a) { return; }
  var s = 0.0;
  for (var i = 0u; i < p.b; i++) { s += A[c * p.b + i]; }
  Y[c] = s / f32(p.b);
}
@compute @workgroup_size(64) fn seScale(@builtin(global_invocation_id) id: vec3u) {
  let c = index(id);
  if (c >= p.a) { return; }
  var s = W[p.g + c];
  for (var j = 0u; j < p.c; j++) {
    var m = W[p.e + j];
    for (var k = 0u; k < p.a; k++) { m += W[p.d + j * p.a + k] * A[k]; }
    s += W[p.f + c * p.c + j] * max(m, 0.0);
  }
  Y[c] = select(clamp(s + 3.0, 0.0, 6.0) / 6.0, 1.0 / (1.0 + exp(-s)), p.h == 1u);
}
@compute @workgroup_size(64) fn seApply(@builtin(global_invocation_id) id: vec3u) {
  let i = index(id);
  if (i >= p.a * p.b) { return; }
  Y[i] = Y[i] * A[i / p.b];
}

// Y += A over a elements (the residual connection).
@compute @workgroup_size(64) fn add(@builtin(global_invocation_id) id: vec3u) {
  let i = index(id);
  if (i >= p.a) { return; }
  Y[i] = Y[i] + A[i];
}

// A (a channels, b × c) resized to d × e, bilinear as PyTorch's interpolate with
// align_corners=False, then B (f channels, d × e) after it: the decoder's skip connection.
@compute @workgroup_size(64) fn resizeConcat(@builtin(global_invocation_id) id: vec3u) {
  let n = p.d * p.e; let i = index(id);
  if (i >= (p.a + p.f) * n) { return; }
  let ch = i / n; let rest = i % n; let y = rest / p.e; let x = rest % p.e;
  if (ch >= p.a) { Y[i] = B[(ch - p.a) * n + rest]; return; }
  if (p.b == p.d && p.c == p.e) { Y[i] = A[ch * n + rest]; return; }
  let fy = max((f32(y) + 0.5) * f32(p.b) / f32(p.d) - 0.5, 0.0); let fx = max((f32(x) + 0.5) * f32(p.c) / f32(p.e) - 0.5, 0.0);
  let y0 = min(u32(floor(fy)), p.b - 1u); let x0 = min(u32(floor(fx)), p.c - 1u);
  let y1 = min(y0 + 1u, p.b - 1u); let x1 = min(x0 + 1u, p.c - 1u);
  let ay = fy - f32(y0); let ax = fx - f32(x0); let base = ch * p.b * p.c;
  let top = A[base + y0 * p.c + x0] * (1.0 - ax) + A[base + y0 * p.c + x1] * ax;
  let bottom = A[base + y1 * p.c + x0] * (1.0 - ax) + A[base + y1 * p.c + x1] * ax;
  Y[i] = top * (1.0 - ay) + bottom * ay;
}
`;

const ACT = { relu: 1, hardswish: 2, gelu: 3 };

let devicePromise = null;
// One device for every network and pass on the page's GPU (the reader's, pass 2's).
export const gpuDevice = () => (devicePromise ??= (async () => {
  const adapter = await globalThis.navigator?.gpu?.requestAdapter();
  const device = adapter ? await adapter.requestDevice() : null;
  device?.lost.then(() => { devicePromise = null; });        // the next networks get a new one
  return device;
})().catch((err) => { devicePromise = null; throw err; }));

// The reader's encoder and decoder: run(x) resolves to [the last stage's channel means, the
// pixel maps (the mask, then the four corners' heat maps) at a stride of 2].
export async function createReaderGpu(graph, weights) {
  try {
    const device = await gpuDevice();
    return device ? build(device, graph, weights, (net) => {
      const N = graph.input, input = net.tensor(3, N, N), e = graph.encoder, d = graph.decoder;
      const blocksOf = (s) => (Array.isArray(s) ? s : s.blocks), fromInput = (s) => !Array.isArray(s) && s.from === "input";
      const f2 = net.stage(input, blocksOf(e.s2)), f4 = net.stage(fromInput(e.s4) ? input : f2, blocksOf(e.s4));
      const f8 = net.stage(f4, blocksOf(e.s8)), f16 = net.stage(f8, blocksOf(e.s16)), f32 = net.stage(f16, blocksOf(e.s32));
      let y = net.separable(f16, d.up16);
      y = net.separable(net.resizeConcat(y, f8, f8.h, f8.w), d.up8);
      y = net.separable(net.resizeConcat(y, f4, f4.h, f4.w), d.up4);
      y = net.separable(net.resizeConcat(y, f2, f2.h, f2.w), d.up2);
      const pix = net.conv(y, graph.pixels);
      // heads "keyboard" also pool the last stage over the model's own mask (reader-net.js), so it comes back whole
      return { input, outputs: graph.heads === "keyboard" ? [net.pool(f32), pix, f32] : [net.pool(f32), pix], last: f32 };
    }) : null;
  } catch (err) {
    console.warn("WebGPU unavailable for the reader, using JavaScript", err);
    return null;
  }
}

// Any other network in the same layer format on the GPU (letters.js: pass 2's aligner): describe(net) lays out its
// passes with net's tensor, conv, stage, separable, resizeConcat and pool, and returns { input, outputs, last }.
// Resolves to { run(x) -> the outputs, lost }, or null where WebGPU is missing or fails to start.
export async function createGpuNet(graph, weights, describe) {
  try {
    const device = await gpuDevice();
    return device ? build(device, graph, weights, describe) : null;
  } catch (err) {
    console.warn(`WebGPU unavailable for ${graph.kind ?? "a network"}, using JavaScript`, err);
    return null;
  }
}

function build(device, graph, weights, describe) {
  const STORAGE = GPUBufferUsage.STORAGE;
  const module = device.createShaderModule({ code: SHADERS });
  const layout = device.createBindGroupLayout({
    entries: [
      { binding: 0, visibility: GPUShaderStage.COMPUTE, buffer: { type: "uniform" } },
      ...[1, 2, 3].map((binding) => ({ binding, visibility: GPUShaderStage.COMPUTE, buffer: { type: "read-only-storage" } })),
      { binding: 4, visibility: GPUShaderStage.COMPUTE, buffer: { type: "storage" } },
    ],
  });
  const pipelines = Object.fromEntries(["conv", "pointwise", "seMean", "seScale", "seApply", "add", "resizeConcat"].map((entryPoint) => [entryPoint,
    device.createComputePipeline({ layout: device.createPipelineLayout({ bindGroupLayouts: [layout] }), compute: { module, entryPoint } })]));
  const buffer = (floats, usage = STORAGE) => device.createBuffer({ size: Math.max(16, floats * 4), usage: usage | GPUBufferUsage.COPY_SRC | GPUBufferUsage.COPY_DST });
  const W = buffer(weights.length);
  device.queue.writeBuffer(W, 0, weights);
  const empty = buffer(4);
  const tensor = (c, h, w) => ({ c, h, w, buf: buffer(c * h * w) });
  const passes = [];
  const pass = (name, count, params, Y, A = empty, B = empty) => {
    const u = device.createBuffer({ size: 64, usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST });
    device.queue.writeBuffer(u, 0, Uint32Array.from({ length: 16 }, (_, i) => params[i] ?? 0));
    const groups = Math.ceil(count / 64);
    passes.push({
      pipeline: pipelines[name], x: Math.min(groups, 65535), y: Math.ceil(groups / 65535),
      bind: device.createBindGroup({ layout, entries: [u, W, A, B, Y].map((b, binding) => ({ binding, resource: { buffer: b } })) }),
    });
  };

  const conv = (t, l) => {
    const oh = Math.floor((t.h + 2 * l.pad - l.k) / l.stride) + 1, ow = Math.floor((t.w + 2 * l.pad - l.k) / l.stride) + 1;
    const out = tensor(l.cout, oh, ow);
    if (l.k === 1 && l.stride === 1 && l.pad === 0 && l.groups === 1) {
      pass("pointwise", Math.ceil(l.cout / 8) * oh * ow, [t.c, l.cout, oh * ow, 0, 0, 0, 0, 0, 0, 0, ACT[l.act] ?? 0, l.w[0], l.b[0]], out.buf, t.buf);
    } else {
      pass("conv", l.cout * oh * ow, [t.c, l.cout, t.h, t.w, oh, ow, l.k, l.stride, l.pad, l.groups, ACT[l.act] ?? 0, l.w[0], l.b[0]], out.buf, t.buf);
    }
    return out;
  };
  const squeezeExcite = (t, l) => {
    const means = buffer(t.c), scale = buffer(t.c);
    pass("seMean", t.c, [t.c, t.h * t.w], means, t.buf);
    pass("seScale", t.c, [t.c, 0, l.sq, l.w1[0], l.b1[0], l.w2[0], l.b2[0], l.gate === "sigmoid" ? 1 : 0], scale, means);
    pass("seApply", t.c * t.h * t.w, [t.c, t.h * t.w], t.buf, scale);
    return t;
  };
  const stage = (t, blocks) => {
    for (const block of blocks) {
      let y = t;
      for (const l of block.layers) y = l.op === "conv" ? conv(y, l) : squeezeExcite(y, l);
      if (block.residual) pass("add", y.c * y.h * y.w, [y.c * y.h * y.w], y.buf, t.buf);
      t = y;
    }
    return t;
  };
  const separable = (t, [dw, pw]) => conv(conv(t, dw), pw);
  const resizeConcat = (a, b, h, w) => {
    const out = tensor(a.c + (b ? b.c : 0), h, w);
    pass("resizeConcat", out.c * h * w, [a.c, a.h, a.w, h, w, b ? b.c : 0], out.buf, a.buf, b ? b.buf : empty);
    return out;
  };
  // The mean of each channel: a 1×1 picture.
  const pool = (t) => {
    const out = tensor(t.c, 1, 1);
    pass("seMean", t.c, [t.c, t.h * t.w], out.buf, t.buf);
    return out;
  };

  const { input, outputs, last } = describe({ tensor, conv, stage, separable, resizeConcat, pool });
  const plane = input.h * input.w, counts = outputs.map((o) => o.c * o.h * o.w), count = counts.reduce((a, b) => a + b, 0);
  const readback = device.createBuffer({ size: count * 4, usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST });
  const normalised = new Float32Array(input.c * plane);
  let busy = Promise.resolve(), lost = false;
  device.lost.then((info) => { lost = true; console.warn("WebGPU device lost", info.message); });

  return {
    input: input.h,
    backend: "webgpu",
    pixels: graph.pixels ? { c: graph.pixels.cout, h: Math.ceil(input.h / 2), w: Math.ceil(input.w / 2) } : null,
    last: { c: last.c, h: last.h, w: last.w },
    get lost() { return lost; },
    // x: Float32Array, 3×N×N in 0..1. Resolves to the outputs, each a Float32Array.
    run(x) {
      const job = busy.then(async () => {
        if (lost) throw new Error("WebGPU device lost");
        for (let c = 0; c < input.c; c++) for (let i = 0, o = c * plane; i < plane; i++) normalised[o + i] = (x[o + i] - graph.mean[c]) / graph.std[c];
        device.queue.writeBuffer(input.buf, 0, normalised);
        const encoder = device.createCommandEncoder();
        const compute = encoder.beginComputePass();
        for (const p of passes) { compute.setPipeline(p.pipeline); compute.setBindGroup(0, p.bind); compute.dispatchWorkgroups(p.x, p.y); }
        compute.end();
        let at = 0;
        outputs.forEach((o, n) => { encoder.copyBufferToBuffer(o.buf, 0, readback, at * 4, counts[n] * 4); at += counts[n]; });
        device.queue.submit([encoder.finish()]);
        await readback.mapAsync(GPUMapMode.READ);
        const all = new Float32Array(readback.getMappedRange()).slice();
        readback.unmap();
        let from = 0;
        return counts.map((n) => all.subarray(from, (from += n)));
      });
      busy = job.catch(() => {});
      return job;
    },
  };
}
