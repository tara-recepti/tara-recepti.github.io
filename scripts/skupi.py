#!/usr/bin/env python3
"""Skuplja nove recepte s nekoliko stranica i sprema ih u data/recepti.json.

Ne kopira recepte: sprema samo naslov, izvor, link, kratki opis (do 200 znakova),
datum i vrstu jela. Pokreće se svako jutro (GitHub Actions) ili ručno:

    python3 scripts/skupi.py

Radi samo sa standardnom Python bibliotekom (bez dodatnih paketa).
"""
import datetime as dt
import html
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parent))
from hrvatski import hrvatski  # noqa: E402
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "recepti.json"
KEEP_DAYS = 45          # koliko dana recept ostaje na stranici
MAX_ITEMS = 400         # najviše recepata u datoteci
MAX_NEW_PER_SOURCE = 25 # najviše novih stranica koje se otvaraju po izvoru u jednom prolazu
UA = "Mozilla/5.0 (compatible; NoviReceptiBot/1.0; osobni pregled novih recepata)"
PAUSE = 1.0             # pauza između zahtjeva prema istoj stranici, da je ne opterećujemo

NOW = dt.datetime.now(dt.timezone.utc)


# ---------- pomoćne funkcije ----------

def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(url, timeout=25):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "hr,en;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        enc = r.headers.get_content_charset() or "utf-8"
    return raw.decode(enc, errors="replace")


def strip_tags(s):
    s = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def short(s, n=200):
    s = strip_tags(s)
    s = re.sub(r"\s*(The post .*? appeared first on .*|Pročitajte više.*|Read more.*)$", "", s)
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].rstrip(",.;:–- ")
    return cut + "…"


def meta(page, prop):
    for pat in (
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]*content=["\']([^"\']*)["\']',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{re.escape(prop)}["\']',
    ):
        m = re.search(pat, page, re.I)
        if m:
            return html.unescape(m.group(1)).strip()
    return ""


def jsonld_recipe(page):
    """Vrati Recipe objekt iz JSON-LD-a ako postoji."""
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>([\s\S]*?)</script>', page, re.I):
        try:
            data = json.loads(m.group(1).strip())
        except Exception:
            continue
        stack = [data]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                t = x.get("@type")
                if t == "Recipe" or (isinstance(t, list) and "Recipe" in t):
                    return x
                if "@graph" in x:
                    stack.append(x["@graph"])
    return {}


def iso_minutes(v):
    """PT1H20M -> 80"""
    if not isinstance(v, str):
        return 0
    m = re.match(r"P(?:\d+D)?T?(?:(\d+)H)?(?:(\d+)M)?", v)
    if not m:
        return 0
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def as_text(v):
    if isinstance(v, list):
        return " ".join(as_text(x) for x in v)
    if isinstance(v, dict):
        return as_text(v.get("name", ""))
    return str(v or "")


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d")


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    for f in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            return dt.datetime.strptime(s, f).astimezone(dt.timezone.utc)
        except ValueError:
            pass
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def iso(d):
    return (d or NOW).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- razvrstavanje po vrsti jela ----------
# Redoslijed je bitan: prvo pravilo koje odgovara određuje vrstu.
VRSTE = [
    ("juhe", r"\b(juh|corb|supa|supe|supi|varivo|variv|manestr|ricet|gulas|paprikas|grah\b|soup|stew|chili|chowder|bisque|pho\b|minestrone)"),
    ("kolaci", r"(kolac|torta|rolic|usecer|karamel|buhtl|banana bre|hrpic|torte|tortu|kolacic|keks|biskvit|stangic|kuglic|rolat|rozen|sit[ae]\b|snit|krafn|fritul|kroasan|strudl|struk|savijac|pita od jabuk|tiramisu|puding|krem[ae]?\b|sladoled|desert|slatk|cokolad|muffin|brownie|cookie|cake|cupcake|dessert|pie\b|crumble|cobbler|fudge|candy|cinnamon roll|banana bread|bars?\b|smuti|smoothie)"),
    ("salate", r"(salat|salad|slaw)"),
    ("dorucak", r"(dorucak|breakfast|brunch|palacink|pancake|waffle|vafl|omlet|omelet|kajgan|jaja|eggs?\b|french toast|granola|zobene|oats|overnight|frittata|quiche|shakshuka)"),
    ("predjela", r"(predjel|namaz|pasteta|dip\b|hummus|humus|grickal|snack|appetizer|bruschett|umak|sos\b|sosovi|sauce|dressing|zimnic|ajvar|marmelad|dzem\b|pekmez|cips|chips|turšij|tursij|kiselo povrce|pickle|salsa)"),
    ("kruh", r"(kruh|hleb|hljeb|pecivo|peciva|pogac|lepinj|kifl|zemick|burek|pita\b|pite|gibanic|zeljanic|bread|bun\b|buns|biscuit|focaccia|pizza|pica\b|pice\b|tortilla|flatbread|rolls?\b)"),
]
POSNO = r"(posn|vegan|bez mesa|meatless|plant[- ]based)"
BRZO = r"(\bbrz|brzinsk|na brzinu|quick|easy weeknight|one[- ]pot|sheet pan|\b(5|10|15|20|25|30)[- ]?(min|minute))"


def razvrstaj(item, hint=""):
    """Dodaje item['vrsta'] i item['oznake'] (brzo, posno)."""
    naslov = norm(item.get("naslov", ""))
    ostalo = norm(" ".join([hint, item.get("opis", "")]))
    vrsta = None
    # najprije gledamo naslov, pa kategoriju izvora; opis zna zavarati pa ga ne gledamo
    for i, txt in enumerate((naslov, norm(hint))):
        for k, pat in VRSTE:
            # u kategorijama izvora "doručak" vrijedi samo ako tako i piše
            if i == 1 and k == "dorucak":
                pat = r"(dorucak|breakfast|brunch)"
            if re.search(pat, txt):
                vrsta = k
                break
        if vrsta:
            break
    item["vrsta"] = vrsta or "glavna"
    oznake = []
    t = item.get("min") or 0
    if (t and t <= 30) or re.search(BRZO, naslov + " " + norm(hint)):
        oznake.append("brzo")
    if re.search(POSNO, naslov + " " + ostalo):
        oznake.append("posno")
    item["oznake"] = oznake
    return item


# ---------- izvori ----------

def iz_stranice(url, izvor, hint="", naslov=""):
    """Otvori stranicu recepta i iz meta podataka uzmi naslov, opis, vrijeme i kategoriju."""
    page = get(url)
    rec = jsonld_recipe(page)
    n = naslov or as_text(rec.get("name")) or meta(page, "og:title") or ""
    n = re.sub(r"\s*[-|–]\s*(Coolinarika|Recepti\.com|Kuhaj\.hr|Budget Bytes).*$", "", n, flags=re.I).strip()
    opis = as_text(rec.get("description")) or meta(page, "og:description") or meta(page, "description")
    mins = iso_minutes(rec.get("totalTime")) or (iso_minutes(rec.get("prepTime")) + iso_minutes(rec.get("cookTime")))
    cat = " ".join([as_text(rec.get("recipeCategory")), as_text(rec.get("keywords")), hint])
    datum = parse_date(rec.get("datePublished") or meta(page, "article:published_time"))
    out = {"naslov": strip_tags(n), "opis": short(opis), "min": mins or None, "_hint": cat, "_datum": datum}
    out.update(ocjene(rec, page))
    return out


def broj(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def ocjene(rec, page):
    """Ocjena, broj glasova i broj komentara s izvorne stranice, ako ih ima."""
    o = {}
    ar = rec.get("aggregateRating") or {}
    if isinstance(ar, dict):
        val, cnt = broj(ar.get("ratingValue")), broj(ar.get("ratingCount") or ar.get("reviewCount"))
        best = broj(ar.get("bestRating")) or 5
        if val and cnt:
            o["ocjena"] = round(val * 5 / best, 2)
            o["glasova"] = int(cnt)
    kom = broj(rec.get("commentCount"))
    if not kom:
        m = re.search(r'"commentCount"\s*:\s*"?(\d+)', page)
        kom = broj(m.group(1)) if m else 0
    if kom:
        o["komentara"] = int(kom)
    return o


def coolinarika(seen):
    """Mjesečne sitemap datoteke s receptima: /sitemap/recepti/GGGG-MM.xml"""
    out = []
    mjeseci = {NOW.strftime("%Y-%m"), (NOW.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")}
    urls = []
    for m in sorted(mjeseci):
        try:
            xml = get(f"https://www.coolinarika.com/sitemap/recepti/{m}.xml")
        except Exception as e:
            log("  coolinarika sitemap", m, e)
            continue
        root = ET.fromstring(xml.encode())
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        for u in root.findall("s:url", ns):
            loc = (u.findtext("s:loc", "", ns) or "").strip()
            lm = parse_date(u.findtext("s:lastmod", "", ns))
            if "/recept/" in loc:
                urls.append((lm or NOW, loc))
    urls.sort(reverse=True)
    for lm, loc in urls:
        if loc in seen:
            continue
        if len(out) >= MAX_NEW_PER_SOURCE:
            break
        try:
            d = iz_stranice(loc, "Coolinarika")
            time.sleep(PAUSE)
        except Exception as e:
            log("  coolinarika", loc, e)
            continue
        if not d["naslov"]:
            continue
        out.append({**d, "url": loc, "izvor": "Coolinarika", "_datum": d["_datum"] or lm})
    return out


RC_KAT = {
    "hladna-predjela": "predjela", "topla-predjela": "predjela", "supe-i-corbe": "juhe",
    "salate": "salate", "glavna-jela": "glavna", "sosovi": "predjela", "torte": "kolaci",
    "kolaci": "kolaci", "riba-i-morski-plodovi": "glavna", "zimnica": "predjela", "pite-i-testa": "kruh",
}


def recepti_com(seen):
    """Stranice kategorija na Recepti.com; recepti su složeni od najnovijeg (veći broj = noviji)."""
    out = []
    nadeni = []
    for kat in RC_KAT:
        try:
            page = get(f"https://www.recepti.com/kuvar/{kat}")
            time.sleep(PAUSE)
        except Exception as e:
            log("  recepti.com", kat, e)
            continue
        for m in re.finditer(rf'href=["\']((?:https://www\.recepti\.com)?/kuvar/{kat}/(\d+)-[^"\'#?]+)["\'][^>]*>([\s\S]*?)</a>', page):
            href, rid, txt = m.groups()
            url = href if href.startswith("http") else "https://www.recepti.com" + href
            nadeni.append((int(rid), url, strip_tags(txt), kat))
    # isti recept se može pojaviti više puta na stranici; zadrži prvi s naslovom
    po_urlu = {}
    for rid, url, txt, kat in nadeni:
        if url not in po_urlu or (txt and not po_urlu[url][2]):
            po_urlu[url] = (rid, url, txt, kat)
    for rid, url, txt, kat in sorted(po_urlu.values(), reverse=True)[:60]:
        if url in seen:
            continue
        if len(out) >= MAX_NEW_PER_SOURCE:
            break
        try:
            d = iz_stranice(url, "Recepti.com", hint=kat.replace("-", " "), naslov=txt if len(txt) > 3 else "")
            time.sleep(PAUSE)
        except Exception as e:
            log("  recepti.com", url, e)
            d = {"naslov": txt, "opis": "", "min": None, "_hint": kat, "_datum": None}
        if not d["naslov"]:
            continue
        d["_vrsta"] = RC_KAT[kat]
        out.append({**d, "url": url, "izvor": "Recepti.com"})
    return out


def rss(url, izvor, preskoci_kat=(), samo_ako_kat=None):
    xml = get(url)
    root = ET.fromstring(xml.encode())
    out = []
    for it in root.iter("item"):
        naslov = strip_tags(it.findtext("title", ""))
        link = (it.findtext("link", "") or "").strip()
        kats = [strip_tags(c.text or "") for c in it.findall("category")]
        if not naslov or not link:
            continue
        if any(k in preskoci_kat for k in kats):
            continue
        if samo_ako_kat and not samo_ako_kat(kats):
            continue
        opis = it.findtext("description", "")
        kom = broj(it.findtext("{http://purl.org/rss/1.0/modules/slash/}comments", ""))
        out.append({**({"komentara": int(kom)} if kom else {}),
            "naslov": naslov, "url": link, "izvor": izvor, "opis": short(opis), "min": None,
            "_hint": " ".join(kats), "_datum": parse_date(it.findtext("pubDate", "")),
        })
    return out


def kuhaj(seen):
    # Kuhaj.hr objavljuje i članke (noževi, cijene...). Zadržimo samo one koji imaju
    # pravu kategoriju jela, ne samo "Uncategorized".
    return rss("https://www.kuhaj.hr/feed", "Kuhaj.hr",
               samo_ako_kat=lambda ks: any(k and k.lower() != "uncategorized" for k in ks))


def budget_bytes(seen):
    return rss("https://www.budgetbytes.com/feed/", "Budget Bytes",
               preskoci_kat=("Recipe Roundups", "Meal Prep Plans", "Meal Plans", "Tips & Tricks"))


FIREBASE_PROJEKT = "recepti-50ad5"
SRPSKI = {"Recepti.com"}  # stranice na srpskom
POZNATI = {"coolinarika.com": "Coolinarika", "recepti.com": "Recepti.com", "kuhaj.hr": "Kuhaj.hr", "budgetbytes.com": "Budget Bytes"}


def izvor_iz_linka(url):
    host = re.sub(r"^www\.", "", urllib.parse.urlsplit(url).hostname or "").lower()
    return POZNATI.get(host, host)


def odobreni_prijedlozi():
    """Linkovi koje su posjetitelji predložili, a Tara odobrila (Firestore: prijedlozi, stanje == odobreno).
    Pravila dopuštaju javno čitanje samo odobrenih prijedloga, pa ključ nije potreban."""
    url = (f"https://firestore.googleapis.com/v1/projects/{FIREBASE_PROJEKT}"
           "/databases/(default)/documents:runQuery")
    upit = {"structuredQuery": {
        "from": [{"collectionId": "prijedlozi"}],
        "where": {"fieldFilter": {"field": {"fieldPath": "stanje"}, "op": "EQUAL",
                                  "value": {"stringValue": "odobreno"}}},
        "limit": 300}}
    req = urllib.request.Request(url, data=json.dumps(upit).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        redovi = json.loads(r.read().decode("utf-8"))
    out = []
    for red in redovi:
        f = (red.get("document") or {}).get("fields") or {}
        u = (f.get("url") or {}).get("stringValue", "").strip()
        if re.match(r"^https://\S+$", u) and u not in out:
            out.append(u)
    return out


IZVORI = [
    ("Coolinarika", coolinarika),
    ("Recepti.com", recepti_com),
    ("Kuhaj.hr", kuhaj),
    ("Budget Bytes", budget_bytes),
]
# BBC Good Food i Allrecipes blokiraju automatsko čitanje, zato ih nema.


# ---------- glavni dio ----------

def main():
    staro = {"recepti": []}
    if DATA.exists():
        try:
            staro = json.loads(DATA.read_text("utf-8"))
        except Exception as e:
            log("Ne mogu pročitati staru datoteku, krećem ispočetka:", e)
    recepti = {r["url"]: r for r in staro.get("recepti", [])}
    seen = set(recepti)
    stanje = {}

    for ime, fn in IZVORI:
        log(f"→ {ime}")
        try:
            novi = fn(seen)
        except Exception as e:
            log(f"  {ime} nije uspio:", e)
            stanje[ime] = "greška"
            continue
        dodano = 0
        for r in novi:
            if r["url"] in recepti:
                continue
            if any(x["izvor"] == r["izvor"] and x["naslov"] == r["naslov"] for x in recepti.values()):
                continue
            datum = r.pop("_datum", None)
            r["kat"] = r.pop("_hint", "")[:200]
            fiksna = r.pop("_vrsta", None)
            if fiksna:
                r["kat_izvora"] = fiksna
            r["datum"] = iso(datum)
            r["dodano"] = iso(NOW)
            if not r.get("min"):
                r.pop("min", None)
            recepti[r["url"]] = r
            dodano += 1
        stanje[ime] = dodano
        log(f"  novih: {dodano}")

    # Prijedlozi posjetitelja koje je Tara odobrila
    try:
        odobreni = odobreni_prijedlozi()
    except Exception as e:
        log("Prijedlozi se ne mogu učitati:", e)
        odobreni = []
    dodano = 0
    for u in odobreni:
        if u in recepti:
            recepti[u]["predlozeno"] = True
            continue
        izvor = izvor_iz_linka(u)
        try:
            r = iz_stranice(u, izvor)
        except Exception as e:
            log("  prijedlog se ne može otvoriti:", u, e)
            continue
        if not r.get("naslov"):
            continue
        r.pop("_datum", None)
        r["kat"] = r.pop("_hint", "")[:200]
        r.update({"url": u, "izvor": izvor, "predlozeno": True, "datum": iso(NOW), "dodano": iso(NOW)})
        if not r.get("min"):
            r.pop("min", None)
        recepti[u] = r
        dodano += 1
        time.sleep(PAUSE)
    stanje["Prijedlozi"] = dodano
    log(f"  odobrenih prijedloga dodano: {dodano}")

    # razvrstaj sve iznova, da se popravci pravila odmah vide i na starijim receptima
    for r in recepti.values():
        r["naslov"] = re.sub(r"\s*\(\d+\)\s*$", "", r["naslov"])  # "Pogača (38)" -> "Pogača"
        razvrstaj(r, r.get("kat", ""))
        fiksna = r.get("kat_izvora")
        # Recepti.com ima vlastite kategorije; vjerujemo im, osim kad naslov
        # glavnog jela jasno kaže da je juha ili salata.
        if fiksna and not (fiksna == "glavna" and r["vrsta"] in ("juhe", "salate")):
            r["vrsta"] = fiksna

    granica = NOW - dt.timedelta(days=KEEP_DAYS)
    # Napisani recepti i odobreni prijedlozi ostaju trajno; ostali nestaju nakon KEEP_DAYS.
    # Hrvatski na karticama: napisani recepti dobiju opis iz uvoda,
    # a nenapisani sa srpskih stranica naslov s hrvatskim riječima.
    for r in recepti.values():
        if r.get("cijeli") and not r.get("opis_hr"):
            try:
                r["opis_hr"] = json.loads((DATA.parent / "r" / f"{r['cijeli']}.json").read_text("utf-8")).get("uvod", "")
            except (OSError, ValueError):
                pass
        if not r.get("cijeli") and r.get("izvor") in SRPSKI and not r.get("naslov_hr"):
            r["naslov_hr"] = hrvatski(r["naslov"])

    trajni = [r for r in recepti.values() if r.get("cijeli") or r.get("predlozeno")]
    ostali = [r for r in recepti.values() if not (r.get("cijeli") or r.get("predlozeno"))
              and (parse_date(r.get("dodano")) or NOW) >= granica]
    ostali.sort(key=lambda r: r.get("datum", ""), reverse=True)
    lista = trajni + ostali[:max(0, MAX_ITEMS - len(trajni))]
    lista.sort(key=lambda r: r.get("datum", ""), reverse=True)

    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps({
        "osvjezeno": iso(NOW),
        "izvori": stanje,
        "recepti": lista,
    }, ensure_ascii=False, indent=1), "utf-8")
    log(f"Spremljeno {len(lista)} recepata u {DATA}")
    # Ako nijedan izvor nije radio, neka posao javi grešku.
    if all(v == "greška" for k, v in stanje.items() if k != "Prijedlozi"):
        sys.exit(1)


if __name__ == "__main__":
    main()
