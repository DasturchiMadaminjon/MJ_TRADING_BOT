"""Bilim bazasi qamrovi: kitob talablari kalit so'zlari ``bilim_bazasi/`` da bormi.

    python scripts/kb_tekshiruv.py [bilim_bazasi]

Bu faqat MATN tekshiruvi: kalit so'z bazada uchrasa "bor" deydi. U AI javobining sifatini
yoki vektor indeksi qurilganini isbotlamaydi (indeks uchun ``build_vectors.py`` ni yurgizing).
"source": "kitob" - talab kitoblarda bor; "intizom" - kitoblarda aniq yozilmagan, bot
sifati uchun qo'shilgan qoida (shuning uchun KB da topilmasligi kutiladi).
"""

import os
import re
from typing import Callable, Dict, List, Optional, Sequence


def _req(rid: str, name: str, any_of: Sequence[str], source: str = "kitob") -> Dict:
    return {"id": rid, "name": name, "any_of": list(any_of), "source": source}


REQUIREMENTS: List[Dict] = [
    _req("T1", "BOS (tuzilma buzilishi)", ["BOS"]),
    _req("T2", "Likvidlik sweep", ["likvidlik", "liquidity sweep"]),
    _req("T3", "CHoCH (trend o'zgarishi)", ["CHoCH"]),
    _req("T4", "Order Block", ["Buyurtma bloki", "order block"]),
    _req("T5", "FVG (nomutanosiblik)", ["FVG", "Nomutanosiblik", "Fair Value Gap"]),
    _req("T6", "Premium / Discount", ["Premium", "Discount"]),
    _req("T7", "Yuqori vaqt (HTF) trendi", ["HTF", "yuqori vaqt"]),
    _req("T8", "Bozor tuzilmasi (HH/HL)", ["tuzilma", "HH"]),
    _req("T9", "Killzone: London / Nyu-York", ["Killzone", "London", "Nyu-York"]),
    _req("T10", "Osiyo sessiyasi", ["Osiyo", "Asian"]),
    _req("T12", "Yangiliklar (2-3 yulduz)", ["yangilik", "news"]),
    _req("T13", "Fibo kirish zonasi", ["0.382", "0.618", "0.786"]),
    _req("T14", "Fibo maqsadlar 1.272 / 1.618", ["1.272", "1.618"]),
    _req("T16", "Engulfing tasdig'i", ["Engulf", "yutuvchi"]),
    _req("T17", "Boshqa sham shakllari", ["Hammer", "Morning Star", "Doji", "Three"]),
    _req("T19", "Retest (qayta sinash)", ["retest"]),
    _req("T20", "Risk 1-2%", ["1%", "2%"]),
    _req("T21", "Stop-Loss majburiy", ["Stop Loss", "Stoploss", "stop-loss"]),
    _req("T23", "Risk/Foyda nisbati", ["1:3", "RR"]),
    _req("T26", "Korrelyatsiya", ["korrelyatsiya", "correlat"]),
    _req("T27", "Psixologiya / FOMO", ["FOMO", "psixolog", "intizom"]),
    _req(
        "T25",
        "Kunlik 2 ta SL dan keyin to'xtash",
        ["kunlik zarar limiti", "kuniga 2 ta stop", "ketma-ket 2 ta"],
        "intizom",
    ),
    _req("T28", "Savdo jurnali", ["savdo jurnali", "trading journal"], "intizom"),
]


def _pattern(keyword: str):
    right = r"(?!\w)" if len(keyword) <= 5 else ""
    return re.compile(r"(?<!\w)" + re.escape(keyword) + right, re.IGNORECASE)


def _read_texts(folder: str) -> Dict[str, str]:
    texts: Dict[str, str] = {}
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(".txt"):
            continue
        try:
            with open(
                os.path.join(folder, name), "r", encoding="utf-8", errors="replace"
            ) as fh:
                texts[name] = fh.read()
        except OSError:
            continue
    return texts


def check_kb(folder: str) -> Optional[List[Dict]]:
    """Har talab uchun {id, name, source, found, files, ok}. Papka yo'q bo'lsa None."""
    if not os.path.isdir(folder):
        return None
    texts = _read_texts(folder)
    results = []
    for req in REQUIREMENTS:
        patterns = [_pattern(k) for k in req["any_of"]]
        found, files = 0, []
        for name, text in texts.items():
            count = sum(len(p.findall(text)) for p in patterns)
            if count:
                found += count
                files.append(name)
        results.append(
            {
                "id": req["id"],
                "name": req["name"],
                "source": req["source"],
                "found": found,
                "files": files,
                "ok": found > 0,
            }
        )
    return results


def main(argv: Sequence[str], out: Callable[[str], None] = print) -> int:
    folder = argv[0] if argv else "bilim_bazasi"
    results = check_kb(folder)
    if results is None:
        out(
            f"'{folder}' papkasi topilmadi. Foydalanish: python scripts/kb_tekshiruv.py [bilim_bazasi]"
        )
        return 1
    for r in results:
        if r["ok"]:
            out(
                f"[BOR]    {r['id']:<4} {r['name']} - {r['found']} marta ({', '.join(r['files'])})"
            )
        elif r["source"] == "intizom":
            out(
                f"[YO'Q]   {r['id']:<4} {r['name']} - kitobda aniq yozilmagan; "
                "bu intizom qoidasi bot sifati uchun qo'shilgan"
            )
        else:
            out(
                f"[YO'Q]   {r['id']:<4} {r['name']} - kalit so'z topilmadi (kitob matnini tekshiring)"
            )
    book = [r for r in results if r["source"] == "kitob"]
    have = sum(1 for r in book if r["ok"])
    out(
        f"KB qamrovi: kitob talablaridan {have}/{len(book)} topildi, {len(book) - have} topilmadi."
    )
    out(
        "Eslatma: bu faqat matn qidiruvi. Vektor indeksini `python build_vectors.py` quradi."
    )
    return 0
