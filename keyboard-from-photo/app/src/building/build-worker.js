// The builder off the page's thread: the build is half a second of arithmetic, and the page keeps moving meanwhile.
// Gets { id, base (the page's address: its kit is fetched beside it), description, options }, answers with the GLB's
// bytes or an error. The same code as the page's (build-keyboard.js), so the same bytes.

import { buildAll, loadKit } from "./build-keyboard.js";

self.onmessage = async ({ data: { id, base, description, options } }) => {
  try {
    const kit = await loadKit(base);
    if (!description) return;                                // only to have the kit ready
    const { glb } = await buildAll(description, kit, options);
    const bytes = glb.byteLength === glb.buffer.byteLength ? glb : glb.slice();
    self.postMessage({ id, bytes: bytes.buffer }, [bytes.buffer]);
  } catch (err) {
    self.postMessage({ id, error: String(err?.message ?? err) });
  }
};
