// Photo -> mug/1, the way the app reads it: the trained model cuts the mug out, the reader
// fits it; if that gives no mug, the reader's own colour and edge cut-outs get a try.
// Shared by the page's worker and the gold harness, so the harness scores what users get.

import { readPhoto, readWithCutout } from "./photo-reader.js";
import { cutOut } from "./cutout-net.js";

// mask: the model's cut-out when it was made elsewhere (the worker runs it on the GPU first).
// hint: the learned reading's tilt (reading-net.js), the fit's starting point.
export function readMug(image, net, { onProgress = () => {}, mask: given = null, hint = null } = {}) {
  if (!net && !given) return readPhoto(image, { onProgress });
  const started = performance.now();
  onProgress(0.02);
  const mask = given ?? cutOut(net, image);
  const cutMs = performance.now() - started;
  onProgress(0.3);
  const byModel = readWithCutout(image, mask, { onProgress: (f) => onProgress(0.3 + 0.6 * f), hint });
  byModel.cutMs = cutMs;
  // A photo the learned reading sees from above stays turned away: the reader's own
  // cut-outs would only find the same mug again, without the hint.
  if (byModel.status === "mug" || byModel.fromAbove) return byModel;
  const own = readPhoto(image, { onProgress: (f) => onProgress(0.9 + 0.1 * f) });
  return own.status === "mug" ? { ...own, cutMs } : byModel;
}
