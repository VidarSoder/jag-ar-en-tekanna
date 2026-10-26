# Jag är en tekanna

## Delar

| Mapp | Vad det är |
|---|---|
| [`token-accounting/`](token-accounting/README.md) | En exakt, granskningsbar logg över varje token som används i projektet och vilken modell som använde den |
| [`time-tracking/`](time-tracking/README.md) | Vart tiden går: varje Claude-tur, varje tidtagen körning (träning, rendering, utvärdering) och manuella poster |
| [`mug-from-photo/`](mug-from-photo/README.md) | Ett foto av en mugg in, en utskrivbar 3D-modell ut, byggd och sparad i webbläsaren (första versionen) |

Varje del har en egen README med sin struktur och sina kommandon. Reglerna för hur
repot är organiserat, hur tokens redovisas och vilket språk som gäller finns i
[CLAUDE.md](CLAUDE.md).

## Prova muggverktyget

```bash
python3 -m http.server 8765 --bind 127.0.0.1 --directory mug-from-photo/app
```

Öppna sedan <http://127.0.0.1:8765>. Klicka på ett exempelfoto eller en exempelform,
eller ladda upp ett eget foto.

## Kopplingar i repot

| Sökväg | Gör |
|---|---|
| `.claude/settings.json` | Claude Code-hooks (tokenloggning, agentvakt, kontroll av uppsättningen, tidtagning per tur) |
| `.claude/launch.json` | lokal webbserver för `mug-from-photo` (port 8765) |
| `.githooks/` | git-hooks: strukturkontroll, synk och verifiering av tokenloggen, commit-trailers |
| `.github/workflows/checks.yml` | CI: strukturkontroll, tokenkontroller, alla delars tester |
| `.gitattributes` | sammanslagningsdrivrutin för tokenloggen |

## Uppsättning, en gång per klon

```bash
token-accounting/bin/tokenledger install
```

Claude Code-sessioner gör det automatiskt när de startar.
