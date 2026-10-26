// The heavy work, off the page's main thread so the animations stay smooth: reading the
// photo, building the solid, baking its shading. Reports progress as it goes.

import Manifold from "../../vendor/manifold-3d@3.5.4/manifold.js";
import { readPhoto } from "../reading/photo-reader.js";
import { buildSolid } from "../building/solid.js";
import { bakeOcclusion } from "../building/occlusion.js";

const wasm = Manifold().then((m) => { m.setup(); return m; });

onmessage = async ({ data: job }) => {
  const send = (message, transfer = []) => postMessage({ id: job.id, ...message }, transfer);
  const progress = (stage) => (fraction) => send({ type: "progress", stage, fraction });
  try {
    if (job.type === "read") {
      const reading = readPhoto(job.image, { onProgress: progress("read") });
      send({ type: "read", reading }, reading.mask ? [reading.mask.buffer] : []);
    } else if (job.type === "build") {
      progress("build")(0);
      const solid = buildSolid(await wasm, job.mug, { longestMm: job.longestMm });
      progress("build")(1);
      const ao = bakeOcclusion(solid.positions, solid.indices, solid.shape, progress("shade"));
      progress("shade")(1);
      const { shape, ...plain } = solid; // shape holds functions, which can't be sent
      send({ type: "built", solid: { ...plain, ao } }, [plain.positions.buffer, plain.indices.buffer, plain.regions.buffer, ao.buffer]);
    }
  } catch (err) {
    send({ type: "error", message: err.message });
  }
};
