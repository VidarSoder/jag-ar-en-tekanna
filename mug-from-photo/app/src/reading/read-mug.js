// Photo -> mug/1, the way the app reads it: the trained model cuts the mug out, the reader
// fits it; if that gives no mug, the reader's own colour and edge cut-outs get a try.
// Shared by the page's worker and the gold harness, so the harness scores what users get.

import { MIN_CUTOUT_FOR_OWN, cutoutShare, preferNearMiss, readPhoto, readWithCutout } from "./photo-reader.js";
import { cutOutParts } from "./cutout-net.js";

// mask: the model's cut-out when it was made elsewhere (the worker runs it on the GPU first);
// handle: its handle output with it, from a model that has one (cutout-net.js cutOutParts).
// hint: the learned reading's tilt (reading-net.js), the fit's starting point.
export function readMug(image, net, { onProgress = () => {}, mask: given = null, handle: givenHandle = null, opening: givenOpening = null, hint = null, camera = null } = {}) {
  if (!net && !given) return readPhoto(image, { onProgress });
  const started = performance.now();
  onProgress(0.02);
  const { mask, handle, opening } = given ? { mask: given, handle: givenHandle, opening: givenOpening } : cutOutParts(net, image);
  const cutMs = performance.now() - started;
  onProgress(0.3);
  const byModel = readWithCutout(image, mask, { onProgress: (f) => onProgress(0.3 + 0.6 * f), hint, camera, handle, opening });
  byModel.cutMs = cutMs;
  // A photo the learned reading sees from above, or as no cup, stays turned away: the reader's
  // own cut-outs would only find the same thing again, without the hint. Nor are they tried when
  // the trained cut-out found next to nothing (MIN_CUTOUT_FOR_OWN).
  if (byModel.status === "mug" || byModel.fromAbove || byModel.notCup || cutoutShare(mask, image.width, image.height) < MIN_CUTOUT_FOR_OWN) return byModel;
  const own = preferNearMiss(byModel, readPhoto(image, { onProgress: (f) => onProgress(0.9 + 0.1 * f) }));
  return own.status === "mug" ? { ...own, cutMs } : byModel;
}
