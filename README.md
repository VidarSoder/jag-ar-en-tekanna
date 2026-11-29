# Jag är en tekanna

## Delar

| Mapp | Vad det är |
|---|---|
| [`token-accounting/`](token-accounting/README.md) | En exakt, granskningsbar logg över varje token som används i projektet och vilken modell som använde den |
| [`time-tracking/`](time-tracking/README.md) | Vart tiden går: varje Claude-tur, varje tidtagen körning (träning, rendering, utvärdering) och manuella poster |
| [`mug-from-photo/`](mug-from-photo/README.md) | **SeeKopp** (inte hotdog): ett foto av en mugg in, en 3D-mugg ut på ett par sekunder, i webbläsaren |
| [`web-shell/`](web-shell/README.md) | Det som foto-till-3D-sajterna delar: utseendet, sidhuvud och sidfot, scenen, Hur funkar det-sidans stil, bygget för publicering och den lokala webbservern. En ändring här når alla sajterna |
| [`keyboard-from-photo/`](keyboard-from-photo/README.md) | **SeeTangent**: ett foto av ett tangentbord in, ett 3D-tangentbord ut, tangent för tangent, med bokstäver, färger och egna detaljer ur fotot (https://tangent-xgm.pages.dev/) |
| [`landing-page/`](landing-page/README.md) | **SeeLab**: sidan som länkar till verktygen (https://seelab.pages.dev/) |

Varje del har en egen README med sin struktur och sina kommandon. Reglerna för hur
repot är organiserat, hur tokens redovisas och vilket språk som gäller finns i
[CLAUDE.md](CLAUDE.md).

## Prova muggverktyget

```bash
python3 mug-from-photo/dev-server.py 4817
```

Öppna sedan <http://127.0.0.1:4817>. Klicka på ett exempelfoto eller en exempelform,
eller ladda upp ett eget foto.

## Kopplingar i repot

| Sökväg | Gör |
|---|---|
| `.claude/settings.json` | Claude Code-hooks (tokenloggning, agentvakt, kontroll av uppsättningen, tidtagning per tur) |
| `.claude/launch.json` | lokala webbservrar: SeeKopp på 4817 (bygget på 4816), SeeTangent på 4818 (bygget på 4819), SeeLab på 4820 |
| `.githooks/` | git-hooks: strukturkontroll, synk och verifiering av tokenloggen, commit-trailers |
| `.github/workflows/checks.yml` | CI: strukturkontroll, tokenkontroller, alla delars tester |
| `.github/workflows/deploy-sites.yml` | Ska publicera SeeTangent och SeeLab på Cloudflare Pages vid push till main; saknar än så länge Cloudflares nyckel, så de publiceras för hand (SeeKopp publiceras av Cloudflares Git-koppling) |
| `.gitattributes` | sammanslagningsdrivrutin för tokenloggen |

## Uppsättning, en gång per klon

```bash
token-accounting/bin/tokenledger install
```

Claude Code-sessioner gör det automatiskt när de startar.
