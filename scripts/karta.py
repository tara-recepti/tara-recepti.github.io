"""Piše sitemap.xml (popis stranica za Google) iz napisanih recepata u data/r/."""
import json
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
ADRESA = "https://tara-recepti.github.io/"


def main():
    redovi = [(ADRESA, datetime.now(timezone.utc).date().isoformat())]
    for f in sorted((ROOT / "data" / "r").glob("*.json")):
        try:
            rid = json.loads(f.read_text("utf-8")).get("id") or f.stem
        except (OSError, ValueError):
            continue
        dan = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).date().isoformat()
        redovi.append((f"{ADRESA}recept.html?r={rid}", dan))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    xml += [f"<url><loc>{escape(u)}</loc><lastmod>{d}</lastmod></url>" for u, d in redovi]
    xml.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(xml) + "\n", "utf-8")
    print(f"sitemap.xml: {len(redovi)} adresa")


if __name__ == "__main__":
    main()
