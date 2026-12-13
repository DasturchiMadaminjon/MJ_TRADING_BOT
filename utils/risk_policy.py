"""Risk siyosati (sof funksiyalar): kitob "bitta savdoga 1% (kamdan-kam 1.5%), maksimum 2%" deydi.

Bot qiymatni JIM o'zgartirmaydi: sukut bo'yicha faqat ogohlantiradi. Qat'iy chegara kerak bo'lsa
``settings.yaml`` da ``risk: {max_risk_pct: 2.0}`` bering: shunda ``trend.risk_perc`` shu qiymatdan
oshmaydi. (MT5 dagi bitta savdo cheklovi ``mt5_max_risk_pct`` alohida: kichik depozitda minimal lot
sig'ishi uchun u 3% da qoldirilgan; ``scripts/risk_guard_settings.py max_risk 2`` bilan tushiring.)
"""

import math
from typing import Dict, List, Optional, Tuple

DEFAULT_RISK_PCT = 2.0
BOOK_RECOMMENDED_PCT = 1.0
BOOK_MAX_PCT = 2.0


def _positive(raw) -> Optional[float]:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value) or value <= 0:
        return None
    return value


def _parsed_risk(cfg: Dict) -> float:
    value = _positive(((cfg or {}).get("trend") or {}).get("risk_perc"))
    return DEFAULT_RISK_PCT if value is None else value


def risk_policy(cfg: Dict) -> Tuple[float, List[str]]:
    """(samarali risk %, izohlar). Qat'iy chegara ``risk.max_risk_pct`` berilgan bo'lsa qo'llanadi."""
    raw = _parsed_risk(cfg)
    effective = raw
    notes: List[str] = []
    cap = _positive(((cfg or {}).get("risk") or {}).get("max_risk_pct"))
    if cap is not None and raw > cap:
        effective = cap
        notes.append(f"Risk {raw:g}% -> {cap:g}% ga cheklandi (risk.max_risk_pct).")
    if effective > BOOK_MAX_PCT:
        notes.append(
            f"Risk {effective:g}% kitob maksimumi ({BOOK_MAX_PCT:g}%) dan yuqori. "
            f"Tavsiya: {BOOK_RECOMMENDED_PCT:g}% (kamdan-kam 1.5%)."
        )
    elif effective > BOOK_RECOMMENDED_PCT:
        notes.append(
            f"Risk {effective:g}%: kitob tavsiyasi {BOOK_RECOMMENDED_PCT:g}% "
            f"(kamdan-kam 1.5%, maksimum {BOOK_MAX_PCT:g}%)."
        )
    return effective, notes


def apply_risk_policy(cfg: Dict) -> List[str]:
    """Qat'iy chegara qiymatni o'zgartirgan bo'lsa ``trend.risk_perc`` ni yangilaydi; izohlarni qaytaradi."""
    effective, notes = risk_policy(cfg)
    if effective != _parsed_risk(cfg) and isinstance((cfg or {}).get("trend"), dict):
        cfg["trend"]["risk_perc"] = effective
    return notes
