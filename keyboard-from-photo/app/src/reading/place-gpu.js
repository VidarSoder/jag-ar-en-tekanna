// The slow part of pass 2's fit (letters.js place: aligner.py _place's correlation of the layout's keys with the
// aligner's marks, at 125 scales) on the GPU, through WebGPU compute shaders. Given the marks' cells and, for each
// scale, the layout keys' cells, every mark-key pair is counted on its offset of the scale's own wrapped grid (atomic
// integer adds, so the counts are exact), the grid is blurred by the same Gaussian along the rows and then the
// columns (the Gaussian is separable, so this is the same sum letters.js makes round each offset), and the grid's
// highest value comes back, for each block of 256 cells. letters.js then sums, in float64 as before, the cells of
// the blocks near the top, so where the page lands does not depend on the GPU's float32 rounding.
//
//   const gpu = await createPlaceGpu();             // null where WebGPU is missing
//   const blocks = await gpu.maxima([ny, nx], kernel, marks, scales);   // marks: [[i, j], ...]; scales: per scale its keys'
//   // [[i, j], ...]; blocks: per scale a Float32Array, the highest value of each 256 cells in a row (cell 256 b on)

import { gpuDevice } from "./reader-gpu.js";

const SHADERS = /* wgsl */ `
struct P { nx: u32, ny: u32, reach: u32, marks: u32, most: u32, rowGroups: u32, at: u32, scales: u32 }
@group(0) @binding(0) var<uniform> p: P;
@group(0) @binding(1) var<storage, read> kern: array<f32>;
@group(0) @binding(2) var<storage, read> cells: array<vec2i>;      // the marks', then each scale's keys' (most a scale)
@group(0) @binding(3) var<storage, read> keyCount: array<u32>;     // each scale's number of key cells
@group(0) @binding(4) var<storage, read_write> A: array<atomic<u32>>;
@group(0) @binding(5) var<storage, read_write> B: array<f32>;
@group(0) @binding(6) var<storage, read_write> top: array<f32>;
var<workgroup> best: array<f32, 256>;

fn cell(w: vec3u, l: u32) -> u32 { return (w.x + w.y * p.rowGroups) * 256u + l; }

// Each mark-key pair onto its offset, wrapped round the scale's grid (the scales from p.at on).
@compute @workgroup_size(256) fn pairs(@builtin(workgroup_id) w: vec3u, @builtin(local_invocation_index) l: u32) {
  let i = cell(w, l); let per = p.marks * p.most;
  if (i >= p.scales * per) { return; }
  let s = i / per; let rest = i % per; let k = rest / p.marks; let m = rest % p.marks;
  if (k >= keyCount[p.at + s]) { return; }
  let a = cells[m]; let b = cells[p.marks + (p.at + s) * p.most + k];
  let x = u32(((a.x - b.x) % i32(p.nx) + i32(p.nx)) % i32(p.nx)); let y = u32(((a.y - b.y) % i32(p.ny) + i32(p.ny)) % i32(p.ny));
  atomicAdd(&A[s * p.nx * p.ny + y * p.nx + x], 1u);
}

// Along the rows, wrapping round the grid's edge.
@compute @workgroup_size(256) fn rows(@builtin(workgroup_id) w: vec3u, @builtin(local_invocation_index) l: u32) {
  let i = cell(w, l); let n = p.nx * p.ny;
  if (i >= p.scales * n) { return; }
  let x = i % p.nx; let start = i - x;
  var s = 0.0;
  for (var d = 0u; d <= 2u * p.reach; d++) { s += f32(atomicLoad(&A[start + (x + p.nx + d - p.reach) % p.nx])) * kern[d]; }
  B[i] = s;
}

// Along the columns, then each workgroup's highest value (a grid is a whole number of workgroups).
@compute @workgroup_size(256) fn columns(@builtin(workgroup_id) w: vec3u, @builtin(local_invocation_index) l: u32) {
  let i = cell(w, l); let n = p.nx * p.ny;
  var s = 0.0;
  if (i < p.scales * n) {
    let rest = i % n; let y = rest / p.nx; let x = rest % p.nx; let base = i - rest;
    for (var d = 0u; d <= 2u * p.reach; d++) { s += B[base + ((y + p.ny + d - p.reach) % p.ny) * p.nx + x] * kern[d]; }
  }
  best[l] = s;
  workgroupBarrier();
  for (var half = 128u; half > 0u; half >>= 1u) {
    if (l < half) { best[l] = max(best[l], best[l + half]); }
    workgroupBarrier();
  }
  if (l == 0u) { top[p.at * n / 256u + w.x + w.y * p.rowGroups] = best[0]; }
}
`;

const GRID_BYTES = 32 * 2 ** 20;                       // each of the two grids a chunk of scales is summed on

export async function createPlaceGpu() {
  try {
    const device = await gpuDevice();
    if (!device) return null;
    const module = device.createShaderModule({ code: SHADERS });
    const kinds = ["uniform", "read-only-storage", "read-only-storage", "read-only-storage", "storage", "storage", "storage"];
    const layout = device.createBindGroupLayout({ entries: kinds.map((type, binding) => ({ binding, visibility: GPUShaderStage.COMPUTE, buffer: { type } })) });
    const pipelines = Object.fromEntries(["pairs", "rows", "columns"].map((entryPoint) => [entryPoint,
      device.createComputePipeline({ layout: device.createPipelineLayout({ bindGroupLayouts: [layout] }), compute: { module, entryPoint } })]));
    let lost = false, busy = Promise.resolve();
    device.lost.then(() => { lost = true; });
    // The two grids, made once and kept: as many scales a chunk as fit (a grid is at most 1024 × 1024 cells, 4 MiB).
    const make = () => device.createBuffer({ size: GRID_BYTES, usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_DST });
    const A = make(), B = make();
    const gridsFor = (n) => ({ per: Math.max(1, Math.floor(GRID_BYTES / (n * 4))), A, B });

    const maxima = async ([ny, nx], kernel, marks, scales) => {
      if (lost) throw new Error("WebGPU device lost");
      const n = nx * ny, { per, A, B } = gridsFor(n), groupsPerGrid = n / 256;
      if (n * 4 > GRID_BYTES) throw new Error(`a grid of ${nx} × ${ny} cells is more than the GPU's grids hold`);
      const most = Math.max(1, ...scales.map((k) => k.length));
      const cells = new Int32Array(2 * (marks.length + scales.length * most));
      marks.forEach(([x, y], m) => { cells[2 * m] = x; cells[2 * m + 1] = y; });
      scales.forEach((keys, s) => keys.forEach(([x, y], k) => { const at = 2 * (marks.length + s * most + k); cells[at] = x; cells[at + 1] = y; }));
      const chunks = [];
      for (let first = 0; first < scales.length; first += per) chunks.push({ first, scales: Math.min(per, scales.length - first) });
      const storage = (data) => {
        const b = device.createBuffer({ size: Math.max(16, data.byteLength), usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_DST });
        device.queue.writeBuffer(b, 0, data);
        return b;
      };
      const kern = storage(Float32Array.from(kernel)), K = storage(cells), C = storage(Uint32Array.from(scales, (k) => k.length));
      const top = device.createBuffer({ size: scales.length * groupsPerGrid * 4, usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC });
      const readback = device.createBuffer({ size: scales.length * groupsPerGrid * 4, usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST });
      const made = [kern, K, C, top, readback];
      const encoder = device.createCommandEncoder();
      const dispatch = (name, threads, params) => {
        const groups = Math.ceil(threads / 256), x = Math.min(groups, 32768), y = Math.ceil(groups / x);
        if (!groups) return;
        const u = device.createBuffer({ size: 32, usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST });
        made.push(u);
        device.queue.writeBuffer(u, 0, Uint32Array.from([nx, ny, (kernel.length - 1) / 2, marks.length, most, x, params.at, params.scales]));
        const bind = device.createBindGroup({ layout, entries: [u, kern, K, C, A, B, top].map((buffer, binding) => ({ binding, resource: { buffer } })) });
        const pass = encoder.beginComputePass();
        pass.setPipeline(pipelines[name]);
        pass.setBindGroup(0, bind);
        pass.dispatchWorkgroups(x, y);
        pass.end();
      };
      for (const c of chunks) {
        const params = { at: c.first, scales: c.scales };
        encoder.clearBuffer(A, 0, c.scales * n * 4);
        dispatch("pairs", c.scales * marks.length * most, params);
        dispatch("rows", c.scales * n, params);
        dispatch("columns", c.scales * n, params);
      }
      encoder.copyBufferToBuffer(top, 0, readback, 0, scales.length * groupsPerGrid * 4);
      device.queue.submit([encoder.finish()]);
      try {
        await readback.mapAsync(GPUMapMode.READ);
        const all = new Float32Array(readback.getMappedRange()).slice();
        readback.unmap();
        return scales.map((_, s) => all.subarray(s * groupsPerGrid, (s + 1) * groupsPerGrid));
      } finally {
        made.forEach((b) => b.destroy());
      }
    };
    return {
      get lost() { return lost; },
      maxima(shape, kernel, marks, scales) {
        const job = busy.then(() => maxima(shape, kernel, marks, scales));
        busy = job.catch(() => {});
        return job;
      },
    };
  } catch (err) {
    console.warn("WebGPU unavailable for the fit, using JavaScript", err);
    return null;
  }
}
