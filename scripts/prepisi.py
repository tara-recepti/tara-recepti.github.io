#!/usr/bin/env python3
"""Za nove recepte iz data/recepti.json napravi cijeli recept na hrvatskom.

Sastojci se prenose (prevedeni i u metričkim mjerama), a koraci se pišu
iznova, vlastitim riječima. Fotografije se ne preuzimaju; stranica crta
jednostavan crtež jela. Na dnu recepta ostaje link na izvor.

Treba ANTHROPIC_API_KEY (GitHub: Settings → Secrets and variables → Actions).
Bez ključa ne radi ništa i stranica i dalje prikazuje linkove.

    python3 scripts/prepisi.py
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skupi  # noqa: E402  (get, strip_tags, jsonld_recipe, meta, log)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "recepti.json"
DIR = ROOT / "data" / "r"

MODEL = os.environ.get("RECEPTI_MODEL", "claude-opus-5-5")
# Najviše recepata koje se prepisuje u jednom jutru (drži trošak pod kontrolom).
DNEVNO = int(os.environ.get("RECEPTI_DNEVNO", "15"))
MAX_ZNAKOVA = 80_000

CRTEZI = ["cake", "pasta", "soup", "chicken", "pancake", "salad", "peppers", "muffin"]

SCHEMA = {
    "type": "object",
    "properties": {
        "je_recept": {"type": "boolean"},
        "naslov": {"type": "string"},
        "uvod": {"type": "string"},
        "porcije": {"type": "integer"},
        "min": {"type": "integer"},
        "tezina": {"type": "string", "enum": ["Lako", "Srednje", "Zahtjevno"]},
        "sastojci": {"type": "array", "items": {"type": "string"}},
        "koraci": {"type": "array", "items": {"type": "string"}},
        "crtez": {"type": "string", "enum": CRTEZI},
    },
    "required": ["je_recept", "naslov", "uvod", "porcije", "min", "tezina", "sastojci", "koraci", "crtez"],
    "additionalProperties": False,
}

SYSTEM = """Pomažeš urediti hrvatsku stranicu s receptima. Dobit ćeš sadržaj jedne stranice s receptom.

Napiši recept na hrvatskom jeziku (standardni hrvatski, ne srpski: npr. "krumpir", "pećnica", "žlica").
- je_recept: false ako stranica nije recept (članak, popis recepata, reklama). Tada ostala polja ostavi prazna ili 0.
- naslov: kratak hrvatski naziv jela, bez brojeva u zagradama i bez emojija.
- uvod: jedna ili dvije vlastite rečenice o jelu. Ne prepisuj autorov uvod.
- sastojci: svi sastojci s količinama, jedan po stavci, npr. "200 g brašna". Prevedi ih na hrvatski i američke mjere (cups, oz, lb, °F) pretvori u metričke.
- koraci: postupak napisan iznova, svojim riječima i redoslijedom koji je kuharu jasan. Ne prepisuj rečenice s izvorne stranice. Zadrži točne temperature, vremena i količine. Svaki korak je jedna stavka, bez rednog broja.
- porcije i min (ukupno vrijeme u minutama): ako ih stranica ne navodi, procijeni razumno.
- crtez: koji od ponuđenih crteža najbolje odgovara jelu.
Ne izmišljaj sastojke ni korake kojih nema na stranici."""


def rid(url):
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def sadrzaj(url):
    page = skupi.get(url)
    rec = skupi.jsonld_recipe(page)
    if rec.get("recipeIngredient") and rec.get("recipeInstructions"):
        keep = {k: rec.get(k) for k in ("name", "description", "recipeYield", "totalTime", "prepTime",
                                        "cookTime", "recipeIngredient", "recipeInstructions", "recipeCategory")}
        return "Podaci o receptu (JSON-LD):\n" + json.dumps(keep, ensure_ascii=False)
    body = re.search(r"<body[\s\S]*</body>", page, re.I)
    html = body.group(0) if body else page
    html = re.sub(r"<(nav|header|footer|aside|form|svg|noscript)[\s\S]*?</\1>", " ", html, flags=re.I)
    tekst = skupi.strip_tags(html)
    if len(tekst) > MAX_ZNAKOVA:
        skupi.log(f"  stranica je preduga ({len(tekst)} znakova), šaljem prvih {MAX_ZNAKOVA}")
        tekst = tekst[:MAX_ZNAKOVA]
    naslov = skupi.meta(page, "og:title")
    return f"Naslov stranice: {naslov}\n\nTekst stranice:\n{tekst}"


def prepisi(client, r):
    import anthropic

    tekst = sadrzaj(r["url"])
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=SYSTEM,
            messages=[{"role": "user", "content": f"Izvor: {r['izvor']}\nLink: {r['url']}\n\n{tekst}"}],
        )
    except anthropic.AuthenticationError:
        skupi.log("  ANTHROPIC_API_KEY nije ispravan, prekidam.")
        raise
    except anthropic.RateLimitError:
        skupi.log("  previše zahtjeva, nastavljam sutra")
        return None
    except anthropic.APIStatusError as e:
        skupi.log(f"  greška API-ja ({e.status_code}): {e.message}")
        return None
    if resp.stop_reason in ("refusal", "max_tokens"):
        skupi.log(f"  preskačem ({resp.stop_reason})")
        return None
    txt = next((b.text for b in resp.content if b.type == "text"), "")
    d = json.loads(txt)
    u = resp.usage
    skupi.log(f"  tokeni: ulaz {u.input_tokens}, izlaz {u.output_tokens}")
    return d


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        skupi.log("Nema ANTHROPIC_API_KEY, recepti ostaju samo kao linkovi.")
        return
    import anthropic

    client = anthropic.Anthropic()
    data = json.loads(DATA.read_text("utf-8"))
    DIR.mkdir(parents=True, exist_ok=True)

    aktivni = set()
    napravljeno = 0
    for r in sorted(data["recepti"], key=lambda x: not x.get("predlozeno")):  # prijedlozi prvi
        r_id = rid(r["url"])
        aktivni.add(r_id)
        if r.get("cijeli") or r.get("nije_recept"):
            continue
        if napravljeno >= DNEVNO:
            continue
        skupi.log(f"→ {r['izvor']}: {r['naslov']}")
        try:
            d = prepisi(client, r)
            time.sleep(skupi.PAUSE)
        except anthropic.AuthenticationError:
            break
        except Exception as e:
            skupi.log("  nije uspjelo:", e)
            continue
        napravljeno += 1
        if not d:
            continue
        if not d["je_recept"] or not d["sastojci"] or not d["koraci"]:
            r["nije_recept"] = True
            continue
        out = {
            "id": r_id, "naslov": d["naslov"].strip(), "uvod": d["uvod"].strip(),
            "porcije": d["porcije"] or None, "min": d["min"] or None, "tezina": d["tezina"],
            "sastojci": [s.strip() for s in d["sastojci"] if s.strip()],
            "koraci": [s.strip() for s in d["koraci"] if s.strip()],
            "crtez": d["crtez"], "izvor": r["izvor"], "url": r["url"], "vrsta": r.get("vrsta"),
        }
        (DIR / f"{r_id}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
        r["cijeli"] = r_id
        r["naslov_hr"] = out["naslov"]
        r["opis_hr"] = out.get("uvod", "")
        if out["min"] and not r.get("min"):
            r["min"] = out["min"]

    # obriši cijele recepte koji su ispali s popisa
    for f in DIR.glob("*.json"):
        if f.stem not in aktivni:
            f.unlink()

    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    ostalo = sum(1 for r in data["recepti"] if not r.get("cijeli") and not r.get("nije_recept"))
    skupi.log(f"Prepisano {napravljeno}, čeka još {ostalo}.")


if __name__ == "__main__":
    main()
