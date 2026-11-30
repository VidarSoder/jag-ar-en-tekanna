# Jag är en tekanna

Ett foto in, en 3D-modell ut, direkt i webbläsaren. En stor AI har lärt upp små modeller som
körs på besökarens egen dator: inget konto, ingen server som läser fotot. Fotot lämnar datorn
bara om man själv väljer att dela det.

| | Prova | Vad den gör |
|---|---|---|
| **SeeTangent** | [tangent-xgm.pages.dev](https://tangent-xgm.pages.dev/) | Tangent eller inte tangent? Ett foto av ett tangentbord blir ett 3D-tangentbord, tangent för tangent, med layout, tryck, färger och egna detaljer ur fotot |
| **SeeKopp** | [kopp-e2j.pages.dev](https://kopp-e2j.pages.dev/) | Kopp eller inte kopp? Ett foto av en kopp blir en 3D-kopp på ett par sekunder, med fotots tryck runt om |
| **SeeLab** | [seelab.pages.dev](https://seelab.pages.dev/) | Sidan som samlar dem |

[![SeeTangent: ett svenskt tangentbord byggt i 3D från ett foto](keyboard-from-photo/app/og.jpg)](https://tangent-xgm.pages.dev/)

[![SeeKopp: en emaljmugg gjord till en 3D-modell från ett foto](mug-from-photo/app/og.jpg)](https://kopp-e2j.pages.dev/)

## Hur det funkar

1. **Läsa.** Små tränade modeller hittar föremålet i fotot och läser det: koppens kontur, form och
   vinkel, eller tangentbordets layout och varje tangents tryck och färg. De körs i webbläsaren
   med WebGPU när den finns.
2. **Bygga.** Läsningen blir en beskrivning, och beskrivningen blir en 3D-modell. Koppen får fotots
   tryck runt om. Tangentbordet byggs del för del: hölje, brytare och tangenter.
3. **Visa.** Modellen går att vrida på och ladda ner.

Varje ändring mäts mot foton som aldrig används i träningen. Mer om hur modellerna är tränade, hur
bra de är och vad det har kostat i tokens: Hur funkar det för
[SeeTangent](https://tangent-xgm.pages.dev/hur-funkar-det) och
[SeeKopp](https://kopp-e2j.pages.dev/hur-funkar-det). Fotonas och verktygens upphov och licenser:
[SeeTangent](https://tangent-xgm.pages.dev/licenser) och
[SeeKopp](https://kopp-e2j.pages.dev/licenser).

## Delar

| Mapp | Vad det är |
|---|---|
| [`keyboard-from-photo/`](keyboard-from-photo/README.md) | **SeeTangent**: sajten, modellerna, träningen och mätningen |
| [`mug-from-photo/`](mug-from-photo/README.md) | **SeeKopp**: sajten, modellerna, träningen och mätningen |
| [`landing-page/`](landing-page/README.md) | **SeeLab**: sidan som länkar till verktygen |
| [`web-shell/`](web-shell/README.md) | Det som sajterna delar: utseendet, sidhuvud och sidfot, scenen, bygget för publicering och den lokala webbservern. En ändring här når alla sajterna |
| [`token-accounting/`](token-accounting/README.md) | En exakt, granskningsbar logg över varje token som används i projektet och vilken modell som använde den |
| [`time-tracking/`](time-tracking/README.md) | Vart tiden går: varje Claude-tur, varje tidtagen körning (träning, rendering, utvärdering) och manuella poster |

Varje del har en egen README med sin struktur och sina kommandon. Reglerna för hur repot är
organiserat, hur tokens redovisas och vilket språk som gäller finns i [CLAUDE.md](CLAUDE.md).

## Kör lokalt

Sajterna behöver bara Python 3 (inga paket att installera):

```bash
python3 keyboard-from-photo/dev-server.py 4818
```

```bash
python3 mug-from-photo/dev-server.py 4817
```

```bash
python3 landing-page/dev-server.py 4820
```

Öppna sedan <http://127.0.0.1:4818> (SeeTangent), <http://127.0.0.1:4817> (SeeKopp) eller
<http://127.0.0.1:4820> (SeeLab). Klicka på ett exempel eller släpp in ett eget foto.

Testerna (Node 24, som i CI):

```bash
node --test keyboard-from-photo/tests/*.test.mjs mug-from-photo/tests/*.test.mjs
```

## Tokens

Varje anrop till en språkmodell i projektet loggas med exakt det antal tokens som leverantören
rapporterade, i en kedjad logg som kontrolleras vid varje commit och i CI. Så läses den:

```bash
token-accounting/bin/tokenledger report
```

## Kopplingar i repot

| Sökväg | Gör |
|---|---|
| `.claude/settings.json` | Claude Code-hooks (tokenloggning, agentvakt, kontroll av uppsättningen, tidtagning per tur) |
| `.claude/launch.json` | lokala webbservrar: SeeKopp på 4817 (bygget på 4816), SeeTangent på 4818 (bygget på 4819), SeeLab på 4820 |
| `.githooks/` | git-hooks: strukturkontroll, synk och verifiering av tokenloggen, commit-trailers |
| `.github/workflows/checks.yml` | CI: strukturkontroll, tokenkontroller, delarnas tester |
| `.gitattributes` | sammanslagningsdrivrutin för tokenloggen |

SeeKopp publiceras av Cloudflare vid varje push. SeeTangent och SeeLab publiceras för hand; hur står
i deras README.

## Uppsättning, en gång per klon

```bash
token-accounting/bin/tokenledger install
```

Claude Code-sessioner gör det automatiskt när de startar.

## Licens

Koden är öppen under MIT-licensen. Den ligger som `LICENSE` i varje del, eftersom roten bara har
projektets gemensamma filer. MIT gäller koden vi har skrivit, men inte:

- foton, exempel, 3D-modeller gjorda av foton, träningsdata och modellernas vikter, som följer sina
  källors licenser (en del bara för icke-kommersiell användning),
- typsnitt och bibliotek från andra (till exempel i `vendor/` och `fonts/`), som har sina egna licenser,
- varumärken och logotyper, som tillhör sina ägare.

Alla källor: [SeeTangent](https://tangent-xgm.pages.dev/licenser),
[SeeKopp](https://kopp-e2j.pages.dev/licenser) och
[`mug-from-photo/LICENSES.md`](mug-from-photo/LICENSES.md).
