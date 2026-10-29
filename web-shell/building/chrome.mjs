// The sites' shared header and footer (web-shell/site/top.html and foot.html), filled in from a
// site's app/site.json, so one change to them reaches every site. A page asks for them with a
// comment naming itself:
//
//   <!--shell:top index-->   <!--shell:foot index-->
//
// The header also switches between the apps (site/sites.json: plainName, label, href, icon),
// the site's own marked as the current one and linked to its start page.
//
// site.json: { logo, mark (SVG markup), name (HTML), plainName, motto,
//              menu: [{ href, label, page }], facts: [{ icon (SVG inner markup), text (HTML) }],
//              extraLinks: [{ href, label, icon }] }
// The page whose name matches a menu item's `page` gets aria-current="page"; the start page
// ("index") carries the site's name as its <h1>, every other page as a <span>.
//
// Used by build-site.mjs, and by the dev server (`node chrome.mjs <app> <page.html>` prints the
// filled page), so the source pages and the built ones look the same.

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "site");
const fill = (template, values) => template.replace(/\{\{(\w+)\}\}/g, (_, k) => values[k] ?? "");

export function renderChrome(app, html) {
  if (!html.includes("<!--shell:")) return html;
  const site = JSON.parse(readFileSync(join(app, "site.json"), "utf8"));
  const top = readFileSync(join(SITE, "top.html"), "utf8").trimEnd();
  const foot = readFileSync(join(SITE, "foot.html"), "utf8").trimEnd();
  const apps = JSON.parse(readFileSync(join(SITE, "sites.json"), "utf8")).filter((a) => a.switch !== false); // (SeeLab, the hub, is listed only for its local address)
  const sites = apps.map((a) => a.plainName === site.plainName
    ? `    <a href="./" aria-current="true" aria-label="${a.label}"><svg viewBox="0 0 24 24" aria-hidden="true">${a.icon}</svg><span>${a.label}</span></a>`
    : `    <a href="${a.href}" aria-label="${a.label}"><svg viewBox="0 0 24 24" aria-hidden="true">${a.icon}</svg><span>${a.label}</span></a>`).join("\n");
  return html.replace(/<!--shell:(top|foot) ([a-z-]+)-->/g, (_, part, page) => part === "top"
    ? fill(top, {
      logo: site.logo, name: site.name, motto: site.motto, nameTag: page === "index" ? "h1" : "span", sites,
      menu: site.menu.map((m) => `    <a href="${m.href}"${m.page === page ? ' aria-current="page"' : ""}>${m.label}</a>`).join("\n"),
    })
    : fill(foot, {
      mark: site.mark, plainName: site.plainName,
      facts: site.facts.map((f) => `    <li><svg viewBox="0 0 24 24" aria-hidden="true">${f.icon}</svg>${f.text}</li>`).join("\n"),
      extraLinks: (site.extraLinks ?? []).map((l) => `    <a href="${l.href}">${l.label}${l.icon ?? ""}</a>`).join("\n"),
    }));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [app, page] = process.argv.slice(2);
  process.stdout.write(renderChrome(app, readFileSync(join(app, page), "utf8")));
}
