"""Srpske riječi u naslovima (npr. s Recepti.com) zamijeni hrvatskima.

Nije pravi prijevod: samo najčešće kuharske riječi, da kartice ne miješaju jezike
dok recept ne bude napisan iznova (tada naslov piše Claude na hrvatskom).
"""
import re

RIJECI = {
    "hleb": "kruh", "hleba": "kruha", "hlebom": "kruhom", "hlebu": "kruhu", "hlepčići": "kruščići",
    "šargarepa": "mrkva", "šargarepe": "mrkve", "šargarepu": "mrkvu", "šargarepom": "mrkvom",
    "pečurke": "gljive", "pečurkama": "gljivama", "pečuraka": "gljiva",
    "pirinač": "riža", "pirinča": "riže", "pirinčom": "rižom", "pirinčem": "rižom",
    "krompir": "krumpir", "krompira": "krumpira", "krompirom": "krumpirom", "krompirići": "krumpirići",
    "testo": "tijesto", "testa": "tijesta", "testom": "tijestom", "testenina": "tjestenina",
    "testenine": "tjestenine", "testeninom": "tjesteninom",
    "mleko": "mlijeko", "mleka": "mlijeka", "mlekom": "mlijekom", "mlečni": "mliječni",
    "pavlaka": "vrhnje", "pavlake": "vrhnja", "pavlakom": "vrhnjem", "pavlaku": "vrhnje",
    "paradajz": "rajčica", "paradajza": "rajčice", "paradajzom": "rajčicom",
    "sos": "umak", "sosom": "umakom", "sosu": "umaku", "sosa": "umaka",
    "trouglovi": "trokuti", "trouglići": "trokutići", "rolnice": "rolice", "rolnica": "rolica",
    "supa": "juha", "supe": "juhe", "supom": "juhom", "kafa": "kava", "kafe": "kave", "kafom": "kavom",
    "spanać": "špinat", "spanaćem": "špinatom", "pasulj": "grah", "pasulja": "graha",
    "beli": "bijeli", "bela": "bijela", "belo": "bijelo", "belim": "bijelim",
    "lešnik": "lješnjak", "lešnika": "lješnjaka", "lešnicima": "lješnjacima",
    "pomorandža": "naranča", "pomorandže": "naranče", "pomorandžom": "narančom",
    "rerna": "pećnica", "rerni": "pećnici", "uskršnji": "uskrsni", "vreme": "vrijeme",
    "ekspandiranim": "napuhanom",
}
_RIJEC = re.compile(r"[A-Za-zČĆĐŠŽčćđšž]+")


def _jedna(m):
    w = m.group(0)
    h = RIJECI.get(w.lower())
    if not h:
        return w
    return h.capitalize() if w[0].isupper() else h


def hrvatski(tekst):
    t = _RIJEC.sub(_jedna, tekst or "")
    # "sa" ostaje samo ispred s, š, z, ž (kao u hrvatskom), inače "s"
    t = re.sub(r"\b([Ss])a (?=[^sSšŠzZžŽ])", r"\1 ", t)
    t = re.sub(r"\*", "", t)
    return re.sub(r"\s+", " ", t).strip()
