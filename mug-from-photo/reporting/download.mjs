// Fetch the error reports (and the photos people chose to send) from Cloudflare into inbox/,
// which git ignores: the photos are other people's and stay out of the repository. Already
// downloaded ones are skipped. Needs `npx wrangler login` on this machine.
//
//   node mug-from-photo/reporting/download.mjs
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const NAMESPACE = "6e1f2191c4ea4da7b6851c5ef27630ca"; // "seekopp-fel", bound as REPORTS on the Pages project
const INBOX = join(dirname(fileURLToPath(import.meta.url)), "inbox");
const wrangler = (args, binary = false) => execFileSync("npx", ["-y", "wrangler@3", "kv", ...args, "--namespace-id", NAMESPACE, "--remote"], { encoding: binary ? null : "utf8", maxBuffer: 1 << 26, stdio: ["ignore", "pipe", "ignore"] });

mkdirSync(INBOX, { recursive: true });
const keys = JSON.parse(wrangler(["key", "list"])).map((k) => k.name).filter((k) => /^(fel|foto)\//.test(k)); // not the rate counters (antal/)
let got = 0;
for (const key of keys) {
  const [kind, id] = key.split("/");
  const file = join(INBOX, kind === "foto" ? `${id}.jpg` : `${id}.json`);
  if (existsSync(file) && kind === "foto") continue;
  if (existsSync(file) && kind === "fel" && JSON.parse(readFileSync(file, "utf8")).photo) continue; // a report changes only when its photo arrives
  writeFileSync(file, wrangler(["key", "get", key], kind === "foto"));
  got++;
}
console.log(`${keys.length} on Cloudflare, ${got} downloaded to ${INBOX}`);
for (const key of keys.filter((k) => k.startsWith("fel/")).sort()) {
  const r = JSON.parse(readFileSync(join(INBOX, `${key.slice(4)}.json`), "utf8"));
  console.log(`${r.id}  ${r.photo ? "foto" : "    "}  ${(r.kind ?? "").padEnd(9)} ${r.models?.cutout ?? "-"}/${r.models?.reading ?? "-"}  ${(r.detail ?? r.message ?? "").slice(0, 80)}`);
}
