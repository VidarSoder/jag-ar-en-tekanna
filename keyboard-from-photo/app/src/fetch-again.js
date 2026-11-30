// A file the page cannot do without, asked for again when the network drops it: a lost connection, a body cut short
// (read turns the response into what is wanted, and fails when it is cut), a busy server (5xx, 408, 429). A missing file
// (404) is missing at once. Resolves to what read returns.

const WAITS = [300, 1200, 3000];                             // ms before each new try

export async function fetchAgain(url, read = (r) => r, { waits = WAITS, ...options } = {}) {
  for (let attempt = 0; ; attempt++) {
    try {
      const r = await fetch(url, options);
      if (!r.ok) throw Object.assign(new Error(`${url}: ${r.status}`), { gone: r.status < 500 && r.status !== 408 && r.status !== 429 });
      return await read(r);
    } catch (err) {
      if (err?.gone || attempt >= waits.length) throw err;
      await new Promise((resolve) => setTimeout(resolve, waits[attempt]));
    }
  }
}

export const asJson = (r) => r.json();
export const asBytes = (r) => {
  if (/text\/html/.test(r.headers?.get("content-type") ?? "")) throw Object.assign(new Error(`${r.url}: a page, not a file`), { gone: true });
  return r.arrayBuffer();
};
