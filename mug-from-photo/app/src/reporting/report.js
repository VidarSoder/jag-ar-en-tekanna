// A failed reading, reported to SeeKopp (the server side is mug-from-photo/reporting/worker.js):
// what failed and why, the app's version and the models' runs, the reading's numbers, the
// photo's size, the timings and the browser. Never the photo itself, unless the person asks to
// send it (sendPhoto): then a fresh JPEG of what they chose, at most 1600 px and without any of
// the original file's metadata, which Cloudflare deletes after 90 days. The privacy text on
// licenser.html says the same.

const APP_VERSION = document.querySelector('meta[name="app-version"]')?.content ?? "dev";
const MAX_SIDE = 1600;
const round = (v, d = 4) => (Number.isFinite(v) ? Math.round(v * 10 ** d) / 10 ** d : undefined);

// kind: "inte-kopp" (read, but no cup), "fel" (something broke), "oppnas-inte" (the photo would
// not open). Resolves to { id, token } for sendPhoto, or null when the report could not be sent.
export async function reportFailure({ kind, reading = null, error = null, photo = null, timing = {} }) {
  const deg = (rad) => round((rad * 180) / Math.PI, 1);
  const body = {
    kind,
    message: reading?.message ?? error?.message ?? "",
    detail: [reading?.detail, error?.stack ?? error?.message].filter(Boolean).join("\n").slice(0, 2000),
    app: APP_VERSION,
    models: reading?.models ?? null,
    reading: reading && {
      status: reading.status, method: reading.method, fitRms: round(reading.fitRms), fromAbove: !!reading.fromAbove,
      hintTilt: reading.hintTilt ?? undefined, cameraPitch: reading.cameraPitch ?? undefined, camera35: reading.camera35 ?? undefined, cutBackend: reading.cutBackend, cutShare: round(reading.cutShare, 3),
      candidates: reading.candidates?.slice(0, 8).map((c) => ({ method: c.method, status: c.status, fitRms: round(c.fitRms), side: c.handleSide, message: c.message?.slice(0, 160) })),
      tilt: reading.camera ? deg(Math.asin(reading.camera.sinTilt)) : undefined,
    },
    photo: photo && { width: photo.width, height: photo.height, type: photo.type ?? undefined },
    timing: Object.fromEntries(Object.entries(timing).map(([k, v]) => [k, Math.round(v)])),
    browser: navigator.userAgent,
    language: navigator.language,
  };
  try {
    const res = await fetch("api/fel", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body), keepalive: true });
    if (!res.ok) return null;
    const { id, token } = await res.json();
    return id && token ? { id, token } : null;
  } catch {
    return null; // offline, or a local server without the reports
  }
}

// The photo of a report, as a new JPEG drawn from its pixels (so no location or camera data).
export async function sendPhoto({ id, token }, bitmap) {
  const s = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = new OffscreenCanvas(Math.round(bitmap.width * s), Math.round(bitmap.height * s));
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const jpeg = await canvas.convertToBlob({ type: "image/jpeg", quality: 0.88 });
  try {
    const res = await fetch(`api/fel/${encodeURIComponent(id)}/foto`, { method: "POST", headers: { "content-type": "image/jpeg", "x-token": token }, body: jpeg });
    return res.ok;
  } catch {
    return false;
  }
}
