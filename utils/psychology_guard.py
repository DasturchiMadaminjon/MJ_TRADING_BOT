"""Psixologiya va FOMO himoyasi (Marcos Leitao 13-bob + Simple Trading Book).

Asosiy qoidalar:
1. Ketma-ket 2 ta zarar (loss_streak >= 2) dan keyin savdoni vaqtincha to'xtatish.
2. FOMO himoyasi: narx POI / Fibo zonasidan juda uzoqlashib ketgan bo'lsa
   (chasing_atr > 1.5), kechikkan kirishni bloklash.
3. Kunlik haddan tashqari savdo (overtrading) cheklovi.
"""

from typing import Tuple


def check_trading_psychology(
    loss_streak: int = 0,
    daily_trades: int = 0,
    max_consecutive_losses: int = 2,
    max_daily_trades: int = 6,
    chasing_atr: float = 0.0,
    max_chase_atr: float = 1.5,
) -> Tuple[bool, str]:
    """Savdoga kirishdan oldin psixologik va intizom tekshiruvi.

    Qaytaradi: (ruxsat_bor: bool, sabab: str)
    """
    if max_consecutive_losses > 0 and loss_streak >= max_consecutive_losses:
        return (
            False,
            f"Psixologik tanaffus: ketma-ket {loss_streak} ta zarar (limit: {max_consecutive_losses}). Xatolarni tahlil qiling.",
        )

    if max_daily_trades > 0 and daily_trades >= max_daily_trades:
        return (
            False,
            f"Overtrading himoyasi: kunlik {daily_trades} ta savdo limitiga yetildi ({max_daily_trades}).",
        )

    if max_chase_atr > 0 and chasing_atr > max_chase_atr:
        return (
            False,
            f"FOMO himoyasi: narx kirish zonasidan {chasing_atr:.2f} ATR uzoqlashgan (maks: {max_chase_atr}).",
        )

    return True, "Psixologik holat va intizom me'yorda."
