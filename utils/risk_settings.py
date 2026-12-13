"""MT5 risk sozlamalarini ko'rish va o'zgartirish (sof mantiq, DB ga get/set orqali).

Sozlamalar bot ishlayotganda ham darrov kuchga kiradi: ``open_trade`` har safar
ularni bazadan o'qiydi. Telegram menyusiga bog'liq emas.
"""

import math
from typing import Dict, Tuple

# alias: (DB kaliti, standart qiymat, tavsif, min, max, min kiritiladimi)
KEYS = {
    "daily_dd": (
        "mt5_daily_dd_pct",
        "3.0",
        "Kunlik zarar limiti, % (undan keyin savdo to'xtaydi)",
        0.0,
        50.0,
        False,
    ),
    "max_risk": (
        "mt5_max_risk_pct",
        "3.0",
        "Bitta savdo uchun maksimal risk, % (kapitalga nisbatan)",
        0.0,
        50.0,
        False,
    ),
    "open_risk": (
        "mt5_max_open_risk_pct",
        "6.0",
        "Umumiy ochiq risk, % (0 = o'chiq)",
        0.0,
        100.0,
        True,
    ),
    "precheck": (
        "mt5_daily_dd_precheck",
        "1",
        "Kunlik byudjetni savdodan OLDIN tekshirish (1 = yoq, 0 = o'chiq)",
        0,
        1,
        True,
    ),
    "max_pos_per_symbol": (
        "mt5_max_pos_per_symbol",
        "1",
        "Bitta instrument + yo'nalishdagi ochiq pozitsiyalar soni (0 = cheklovsiz)",
        0,
        20,
        True,
    ),
    "weekly_dd": (
        "mt5_weekly_dd_pct",
        "6.0",
        "Haftalik zarar limiti, % (dushanba 00:00 UTC dan; 0 = o'chiq)",
        0.0,
        100.0,
        True,
    ),
    "total_dd": (
        "mt5_total_dd_pct",
        "12.0",
        "Umumiy drawdown kill-switch, % (pik equity dan; 0 = o'chiq)",
        0.0,
        100.0,
        True,
    ),
}

# Faqat butun son qabul qiladigan nomlar (saqlashda ham ".0" siz yoziladi).
INTEGER_ALIASES = ("precheck", "max_pos_per_symbol")

# Qisqa nomlar (v27.6): KEYS da ikki marta ro'yxatlanmaydi, set_value da asl nomga aylanadi.
ALIASES = {"max_pos": "max_pos_per_symbol"}


# Kill-switch holati (hisob raqami bilan yoziladi): chandiq, pik equity, "xabar yuborildi" belgisi.
KILL_SWITCH_PREFIXES = ("mt5_kill_switch_", "mt5_peak_equity_", "mt5_alert_total_")


def reset_kill_switch(db) -> int:
    """Umumiy drawdown kill-switch ni o'chiradi va pik equity ni qayta boshlaydi.

    Keyingi savdo urinishida joriy equity yangi pik bo'ladi. O'chirilgan yozuvlar soni.
    """
    return sum(db.delete_settings_by_prefix(p) for p in KILL_SWITCH_PREFIXES)


def get_all(db) -> Dict[str, str]:
    return {a: str(db.get_setting(k[0], k[1])) for a, k in KEYS.items()}


def _parse(raw) -> float:
    value = float(str(raw).strip().replace(",", "."))
    if math.isnan(value) or math.isinf(value):
        raise ValueError("son emas")
    return value


def set_value(db, alias: str, raw) -> Tuple[bool, str]:
    """Qiymatni tekshirib saqlaydi. (ok, xabar). Qisqa nom (``max_pos``) ham qabul qilinadi."""
    alias = ALIASES.get(alias, alias)
    if alias not in KEYS:
        return False, f"Noma'lum nom: {alias}. Mumkin: {', '.join(KEYS)}"
    key, _default, desc, lo, hi, zero_ok = KEYS[alias]
    try:
        value = _parse(raw)
    except ValueError:
        return False, f"{alias}: '{raw}' son emas."
    if value < lo or value > hi or (value == lo and not zero_ok):
        low = f">= {lo:g}" if zero_ok else f"> {lo:g}"
        return (
            False,
            f"{alias}: qiymat {low} va <= {hi:g} bo'lishi kerak ({value:g} berildi).",
        )
    if alias == "precheck":
        if value not in (0.0, 1.0):
            return False, "precheck: faqat 0 yoki 1."
        stored = str(int(value))
    elif alias in INTEGER_ALIASES:
        if value != int(value):
            return False, f"{alias}: butun son bo'lishi kerak ({value:g} berildi)."
        stored = str(int(value))
    else:
        stored = str(value)
    db.set_setting(key, stored)
    return True, f"{alias} = {stored}  ({desc})"


def render(db) -> str:
    values = get_all(db)
    lines = ["Risk sozlamalari:"]
    for alias, (key, default, desc, *_rest) in KEYS.items():
        lines.append(f"  {alias:<10} = {values[alias]:<6} {desc}  [standart {default}]")
    return "\n".join(lines)


def main(argv, db) -> int:
    """argv: [] -> ko'rsatadi; [nom, qiymat] -> o'zgartiradi. Chiqish kodi."""
    import sys

    if not argv:
        print(render(db))
        return 0
    if len(argv) == 1 and argv[0] == "kill_reset":
        count = reset_kill_switch(db)
        print(
            f"Kill-switch o'chirildi ({count} yozuv). Keyingi savdoda joriy equity "
            f"yangi pik bo'ladi."
        )
        return 0
    if len(argv) != 2:
        print(
            "Foydalanish: risk_guard_settings.py [nom qiymat] | kill_reset",
            file=sys.stderr,
        )
        return 2
    ok, msg = set_value(db, argv[0], argv[1])
    if not ok:
        print(msg, file=sys.stderr)
        return 2
    print("Saqlandi: " + msg)
    return 0
