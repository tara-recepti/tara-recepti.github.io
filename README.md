# Novi recepti

Stranica koja svako jutro skuplja nove recepte s Coolinarike, Recepti.com, Kuhaj.hr i Budget Bytesa
i slaže ih po vrsti jela (juhe, glavna jela, kolači, salate, doručak, predjela, kruh i pite),
s oznakama "Brzo" i "Posno".

Stranica ne kopira recepte: prikazuje samo naslov, izvor, kratki opis i link na original.

- `index.html` – sama stranica
- `data/recepti.json` – popis recepata (puni ga skripta)
- `scripts/skupi.py` – skripta koja skuplja recepte (samo standardni Python)
- `.github/workflows/osvjezi.yml` – svako jutro u 5:00 UTC pokrene skriptu i objavi stranicu na GitHub Pages

Ručno osvježavanje: Actions → "Osvježi recepte" → Run workflow.

BBC Good Food i Allrecipes nisu uključeni jer blokiraju automatsko čitanje.
