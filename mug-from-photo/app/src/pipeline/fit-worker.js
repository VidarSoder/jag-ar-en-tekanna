// One body fit (reading/body-fit.js), run beside the others: the pipeline worker hands each
// photo's independent fits (the free shape and the straight walls) to a few of these.

import { fitBody } from "../reading/body-fit.js";

onmessage = ({ data: { id, job } }) => {
  try {
    postMessage({ id, fit: fitBody(job.observed, null, () => {}, job.hint, job.shape) });
  } catch (err) {
    postMessage({ id, error: err.message });
  }
};
