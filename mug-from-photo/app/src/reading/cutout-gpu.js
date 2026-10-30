// The cut-out model on the GPU, through WebGPU compute shaders: the same graph and weights
// as cutout-net.js (model.json, model.bin) and the same answer, in milliseconds instead of
// a second or two. The network needs only four kinds of pass: a convolution (any kernel,
// stride and groups, with its bias and activation: ReLU, hardswish or GELU), squeeze-and-excitation, a residual add,
// and a bilinear resize joined to the next skip connection. Every buffer and pass is made
// once; a run uploads the photo, sends all passes in one go and reads the logits back.
//
// createCutoutGpu resolves to null where WebGPU is missing or fails to start; the caller
// then uses cutout-net.js, which works everywhere.

const SHADERS = /* wgsl */ `
struct P { a: u32, b: u32, c: u32, d: u32, e: u32, f: u32, g: u32, h: u32, i: u32, j: u32, k: u32, l: u32, m: u32, n: u32, o: u32, q: u32 }
@group(0) @binding(0) var<uniform> p: P;
@group(0) @binding(1) var<storage, read> W: array<f32>;
@group(0) @binding(2) var<storage, read> A: array<f32>;
@group(0) @binding(3) var<storage, read> B: array<f32>;
@group(0) @binding(4) var<storage, read_write> Y: array<f32>;

// GELU as PyTorch's exact one, x·Φ(x), with erfc as in cutout-net.js (Numerical Recipes, 1.2e-7).
fn gelu(v: f32) -> f32 {
  let z = abs(v) / 1.41421356; let t = 1.0 / (1.0 + 0.5 * z);
  let erfc = t * exp(-z * z - 1.26551223 + t * (1.00002368 + t * (0.37409196 + t * (0.09678418 + t * (-0.18628806 + t * (0.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-0.82215223 + t * 0.17087277)))))))));
  return 0.5 * v * select(erfc, 2.0 - erfc, v >= 0.0);
}
fn act(v: f32, kind: u32) -> f32 {
  if (kind == 1u) { return max(v, 0.0); }
  if (kind == 2u) { return v * clamp(v + 3.0, 0.0, 6.0) / 6.0; }
  if (kind == 3u) { return gelu(v); }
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

// Squeeze-and-excitation, in three passes over a tensor of a channels, b pixels each:
// the channel means; the two small layers to a scale per channel (c sq, d w1, e b1, f w2, g b2,
// h 1 for a true sigmoid gate, else the hard one); then the tensor scaled in place.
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
  if (p.h == 1u) { Y[c] = 1.0 / (1.0 + exp(-s)); } else { Y[c] = clamp(s + 3.0, 0.0, 6.0) / 6.0; }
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

// One device for every model on the page (the cut-out and the reading model).
let devicePromise = null;
const gpuDevice = () => (devicePromise ??= (async () => {
  const adapter = await globalThis.navigator?.gpu?.requestAdapter();
  return adapter ? adapter.requestDevice() : null;
})());

export function createCutoutGpu(graph, weights) {
  return create("the cut-out model", graph, weights, (net) => {
    const N = graph.input, input = net.tensor(3, N, N), e = graph.encoder, d = graph.decoder;
    const f2 = net.stage(input, e.s2), f4 = net.stage(e.s4From === "input" ? input : f2, e.s4), f8 = net.stage(f4, e.s8), f16 = net.stage(f8, e.s16);
    let y = net.separable(f16, d.up16);
    y = net.separable(net.resizeConcat(y, f8, f8.h, f8.w), d.up8);
    y = net.separable(net.resizeConcat(y, f4, f4.h, f4.w), d.up4);
    y = net.separable(net.resizeConcat(y, f2, f2.h, f2.w), d.up2);
    return { input, output: net.resizeConcat(net.conv(y, graph.head), null, N, N) };
  });
}

// The reading model (reading-net.js): MobileNetV3-Small's stages, the mean of each channel,
// and two fully connected layers (each a 1×1 convolution of a 1×1 picture).
export function createReadingGpu(graph, weights) {
  return create("the reading model", graph, weights, (net) => {
    const S = graph.input, input = net.tensor(4, S, S);
    let v = net.pool(net.stage(input, graph.features));
    for (const l of graph.head) v = net.conv(v, { k: 1, stride: 1, pad: 0, groups: 1, cin: l.cin, cout: l.cout, act: l.act, w: l.w, b: l.b });
    return { input, output: v };
  });
}

async function create(what, graph, weights, describe) {
  try {
    const device = await gpuDevice();
    return device ? build(device, graph, weights, describe) : null;
  } catch (err) {
    console.warn(`WebGPU unavailable for ${what}, using JavaScript`, err);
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
  const pipelines = Object.fromEntries(["conv", "seMean", "seScale", "seApply", "add", "resizeConcat"].map((entryPoint) => [entryPoint,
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
    pass("conv", l.cout * oh * ow, [t.c, l.cout, t.h, t.w, oh, ow, l.k, l.stride, l.pad, l.groups, ACT[l.act] ?? 0, l.w[0], l.b[0]], out.buf, t.buf);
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

  const { input, output } = describe({ tensor, conv, stage, separable, resizeConcat, pool });
  const plane = input.h * input.w, count = output.c * output.h * output.w;
  const readback = device.createBuffer({ size: count * 4, usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST });
  const normalised = new Float32Array(input.c * plane);
  let busy = Promise.resolve(), lost = false;
  device.lost.then((info) => { lost = true; console.warn("WebGPU device lost", info.message); });

  return {
    input: input.h,
    backend: "webgpu",
    get lost() { return lost; },
    // x: Float32Array, channels×N×N in 0..1. Resolves to the outputs (the cut-out's logits,
    // N×N, as cutout-net.js's run; or the reading model's values, as reading-net.js's run).
    run(x) {
      const job = busy.then(async () => {
        if (lost) throw new Error("WebGPU device lost");
        for (let c = 0; c < input.c; c++) for (let i = 0, o = c * plane; i < plane; i++) normalised[o + i] = (x[o + i] - graph.mean[c]) / graph.std[c];
        device.queue.writeBuffer(input.buf, 0, normalised);
        const encoder = device.createCommandEncoder();
        const compute = encoder.beginComputePass();
        for (const p of passes) { compute.setPipeline(p.pipeline); compute.setBindGroup(0, p.bind); compute.dispatchWorkgroups(p.x, p.y); }
        compute.end();
        encoder.copyBufferToBuffer(output.buf, 0, readback, 0, count * 4);
        device.queue.submit([encoder.finish()]);
        await readback.mapAsync(GPUMapMode.READ);
        const out = new Float32Array(readback.getMappedRange()).slice();
        readback.unmap();
        return out;
      });
      busy = job.catch(() => {});
      return job;
    },
  };
}
