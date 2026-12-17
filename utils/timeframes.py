"""Vaqt oynalari: skaner oynasiga mos HAQIQIY yuqori oynani tanlash (MTF).

Muammo: skaner `timeframe: 1h` da ishlasa-yu, "yuqori oyna" ham qat'iy 1h bo'lsa,
EMA200 trend filtri o'sha oynaning o'ziga qaraydi va MTF mantiqiy ma'noni yo'qotadi.
"""

from typing import Mapping, Optional

# Birja moduli (utils/exchange.py) qo'llaydigan oynalar; 4h 1h dan resample qilinadi.
SUPPORTED = ("1m", "5m", "15m", "30m", "1h", "4h", "1d")

# Skaner oynasi -> sukut bo'yicha yuqori oyna (har doim qat'iy yuqoriroq)
AUTO_HTF = {
    "1m": "15m",
    "5m": "1h",
    "15m": "1h",
    "30m": "4h",
    "1h": "4h",
    "4h": "1d",
}


def resolve_htf(base_tf: str, mtf_cfg: Optional[Mapping] = None) -> str:
    """`mtf.higher_tf` berilgan bo'lsa shuni, aks holda avtomatik yuqori oyna.

    1d dan yuqori qo'llab-quvvatlanadigan oyna yo'q: 1d qaytadi.
    Noma'lum `base_tf` o'zgarishsiz qaytadi.
    """
    explicit = (mtf_cfg or {}).get("higher_tf")
    if explicit in SUPPORTED:
        return explicit
    return AUTO_HTF.get(base_tf, base_tf)
