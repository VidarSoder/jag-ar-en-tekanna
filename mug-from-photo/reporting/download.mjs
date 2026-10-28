// Fetch what people sent from Cloudflare into inbox/, which git ignores (other people's photos
// stay out of the repository): error reports and their photos into inbox/ (<id>.json, <id>.jpg),
// gallery shares into inbox/galleri/ (<id>.json, <id>-foto.jpg, <id>-bild.jpg). Already
// downloaded ones are skipped. Needs `npx wrangler login` on this machine.
//
//   node mug-from-photo/reporting/download.mjs
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const NAMESPACE = "6e1f2191c4ea4da7b6851c5ef27630ca"; // "seekopp-fel", bound as REPORTS on the Pages project
const INBOX = join(dirname(fileURLToPath(import.meta.url)), "inbox");
const wrangler = (args, binary = false) => execFileSync("npx", ["-y", "wrangler@3", "kv", ...args, "--namespace-id", NAMESPACE], { encoding: binary ? null : "utf8", maxBuffer: 1 << 26, stdio: ["ignore", "pipe", "ignore"] });

// Where each kind of key goes, and when it is settled (a report or share changes until its pictures are in).
const PLACE = {
  fel: (id) => [join(INBOX, `${id}.json`), (r) => r.photoSent],
  foto: (id) => [join(INBOX, `${id}.jpg`)],
  galleri: (id) => [join(INBOX, "galleri", `${id}.json`), (r) => r.photo && r.picture],
  "galleri-foto": (id) => [join(INBOX, "galleri", `${id}-foto.jpg`)],
  "galleri-bild": (id) => [join(INBOX, "galleri", `${id}-bild.jpg`)],
};

mkdirSync(join(INBOX, "galleri"), { recursive: true });
const keys = JSON.parse(wrangler(["key", "list"])).map((k) => k.name).filter((k) => PLACE[k.split("/")[0]]); // not the rate counters (antal/)
let got = 0;
for (const key of keys) {
  const [kind, id] = key.split("/");
  const [file, settled] = PLACE[kind](id);
  if (existsSync(file) && (!settled || settled(JSON.parse(readFileSync(file, "utf8"))))) continue;
  writeFileSync(file, wrangler(["key", "get", key], kind.includes("foto") || kind.includes("bild")));
  got++;
}
console.log(`${keys.length} on Cloudflare, ${got} downloaded to ${INBOX}`);
for (const key of keys.filter((k) => k.startsWith("fel/")).sort()) {
  const r = JSON.parse(readFileSync(join(INBOX, `${key.slice(4)}.json`), "utf8"));
  console.log(`fel      ${r.id}  ${r.photoSent ? "foto" : "    "}  ${(r.kind ?? "").padEnd(9)} ${r.models?.cutout ?? "-"}/${r.models?.reading ?? "-"}  ${(r.detail ?? r.message ?? "").slice(0, 80)}`);
}
for (const key of keys.filter((k) => k.startsWith("galleri/")).sort()) {
  const r = JSON.parse(readFileSync(join(INBOX, "galleri", `${key.slice(8)}.json`), "utf8"));
  console.log(`galleri  ${r.id}  gjord ${r.made}  ${r.photo ? "foto" : "    "} ${r.picture ? "bild" : "    "}  ${r.models?.cutout ?? "-"}`);
}
