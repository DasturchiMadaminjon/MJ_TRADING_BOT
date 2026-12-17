"""yfinance 1h/730d bo'sh javob muammosini aniqlash (faqat o'qiydi, hech narsani o'zgartirmaydi).

Ishga tushirish (bot papkasida, bot ishlayotgan bo'lsa ham bo'ladi):
    python yf_diag.py

Har bir (ticker, period) uchun 3 ta urinish qiladi va natijani chiqaradi:
OK/FAIL, qatorlar soni, vaqt va xato matni. Natijani to'liq yuboring.
"""
from __future__ import annotations

import logging
import time

import yfinance as yf

TICKERS = ("GBPUSD=X", "AUDUSD=X", "USDCHF=X")
PERIODS = ("730d", "365d", "90d", "30d")
ATTEMPTS = 3
PAUSE_SEC = 2.0  # so'rovlar orasida; Yahoo'ni yana band qilmaslik uchun ketma-ket


def one_try(ticker: str, period: str) -> tuple[bool, int, float, str]:
    """Bitta so'rov: (muvaffaqiyat, qatorlar soni, sekund, xato matni)."""
    started = time.monotonic()
    try:
        try:
            df = yf.Ticker(ticker).history(
                period=period, interval="1h", auto_adjust=True, raise_errors=True
            )
        except TypeError:  # eski yfinance'da raise_errors yo'q
            df = yf.Ticker(ticker).history(period=period, interval="1h", auto_adjust=True)
        elapsed = time.monotonic() - started
        rows = 0 if df is None else len(df)
        if rows == 0:
            return False, 0, elapsed, "bo'sh javob"
        return True, rows, elapsed, ""
    except Exception as exc:  # noqa: BLE001 - diagnostika: har qanday xatoni ko'rsatamiz
        return False, 0, time.monotonic() - started, f"{type(exc).__name__}: {exc}"


def main() -> None:
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # takroriy shovqinni o'chiramiz
    print(f"yfinance {yf.__version__}")
    summary: dict[tuple[str, str], int] = {}
    for ticker in TICKERS:
        for period in PERIODS:
            ok_count = 0
            for attempt in range(1, ATTEMPTS + 1):
                ok, rows, sec, err = one_try(ticker, period)
                ok_count += ok
                status = f"OK rows={rows}" if ok else f"FAIL {err}"
                print(f"{ticker} {period:>4} urinish {attempt}: {status} ({sec:.1f}s)")
                time.sleep(PAUSE_SEC)
            summary[(ticker, period)] = ok_count
    print("\nXULOSA (muvaffaqiyatli/urinish):")
    for (ticker, period), ok_count in summary.items():
        print(f"  {ticker} {period:>4}: {ok_count}/{ATTEMPTS}")


if __name__ == "__main__":
    main()
