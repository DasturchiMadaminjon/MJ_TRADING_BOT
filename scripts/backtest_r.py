"""Halol R-asosli backtest (botning o'z indikatori bilan, Telegramsiz).

    python scripts/backtest_r.py --source yahoo --symbols "EUR/USD,XAU/USD"
    python scripts/backtest_r.py --source csv --csv-dir tarix --symbols "EUR/USD"
    python scripts/backtest_r.py --source ccxt --symbols "BTC/USDT" --since 2026-01-01

Manbalar:
  yahoo - jonli bot ishlatadigan yfinance qatlami (15m uchun oxirgi ~60 kun);
  ccxt  - Binance ochiq ma'lumoti (kalit kerak emas), kripto uchun uzun davr;
  csv   - o'z fayllaringiz: ``--csv-dir/EUR_USD.csv`` (timestamp,open,high,low,close).

Natija R birligida, xarajat bilan, ikki yarimga bo'lingan va ishonch oralig'i
bilan chiqadi (``utils/backtest_r.py``). Sozlama faylidan faqat ``symbols``,
``timeframe``, ``smc`` va ``mtf`` o'qiladi; maxfiy qiymatlar hech qachon
chiqarilmaydi. Bu prognoz yoki kafolat emas.
Loyiha papkasidan ishga tushiring.
"""

import argparse
import csv
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import backtest_r as bt  # noqa: E402
from utils.timeframes import resolve_htf  # noqa: E402

SOURCES = ("yahoo", "ccxt", "csv")
DEFAULT_TF = "15m"
DEFAULT_MIN_QUALITY = 75.0
HTF_FETCH_LIMIT = 250
_PANDAS_RULE = {
    "1m": "1min",
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "1h",
    "4h": "4h",
    "1d": "1D",
}
_TF_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
}

GenerateFactory = Callable[[Mapping[str, Any], str], Callable[..., Any]]


# ----------------------------------------------------------------------------------
# Argumentlar
# ----------------------------------------------------------------------------------
def _number(low: float, high: float, name: str, integer: bool = False) -> Any:
    def parse(text: str) -> Any:
        try:
            value = int(text) if integer else float(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{name}: son kerak: {text!r}")
        if not low <= value <= high or value != value:
            raise argparse.ArgumentTypeError(f"{name}: {low:g} .. {high:g} oralig'ida")
        return value

    return parse


def _symbols(text: str) -> List[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Halol R-asosli backtest")
    parser.add_argument("--source", choices=SOURCES, default="yahoo")
    parser.add_argument(
        "--symbols",
        type=_symbols,
        default=None,
        help="vergul bilan (standart: sozlama)",
    )
    parser.add_argument(
        "--tf", default=None, help="skaner oynasi (standart: sozlama/15m)"
    )
    parser.add_argument("--config", default="config/settings.yaml")
    parser.add_argument(
        "--min-quality",
        type=_number(0, 100, "min-quality"),
        default=None,
        help="sifat chegarasi (standart: sozlamadagi smc.min_quality, bo'lmasa 75)",
    )
    parser.add_argument("--window", type=_number(50, 2000, "window", True), default=200)
    parser.add_argument(
        "--max-hold", type=_number(1, 1000, "max-hold", True), default=50
    )
    parser.add_argument(
        "--cooldown", type=_number(0, 1000, "cooldown", True), default=0
    )
    parser.add_argument(
        "--cost-bps",
        type=_number(0, 500, "cost-bps"),
        default=10.0,
        help="aylana xarajat, bazis punkt (komissiya+spred+slippage), standart 10",
    )
    parser.add_argument(
        "--split",
        type=_number(0.1, 0.9, "split"),
        default=0.5,
        help="birinchi yarim ulushi",
    )
    parser.add_argument("--trades", type=_number(1, 5000, "trades", True), default=100)
    parser.add_argument("--risk-pct", type=_number(0.01, 100, "risk-pct"), default=1.0)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--csv-dir", default=".", help="csv manbasi uchun papka")
    parser.add_argument("--since", default=None, help="YYYY-MM-DD (csv/ccxt)")
    parser.add_argument(
        "--max-bars", type=_number(300, 200000, "max-bars", True), default=5000
    )
    parser.add_argument("--csv-out", default=None, help="savdolar ro'yxati uchun fayl")
    return parser


# ----------------------------------------------------------------------------------
# Sozlama (faqat kerakli kalitlar o'qiladi; hech narsa chiqarilmaydi)
# ----------------------------------------------------------------------------------
def load_config(path: str) -> Dict[str, Any]:
    """YAML ni o'qiydi; fayl yo'q bo'lsa ``{}``; mapping bo'lmasa ``ValueError``."""
    if not os.path.exists(path):
        return {}
    import yaml

    with open(path, "r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Sozlama fayli mapping (kalit: qiymat) bo'lishi kerak.")
    return data


def resolve_symbols(cfg: Mapping[str, Any], arg: Optional[Sequence[str]]) -> List[str]:
    if arg:
        return list(arg)
    value = cfg.get("symbols") or []
    return [str(s) for s in value]


def resolve_timeframe(cfg: Mapping[str, Any], arg: Optional[str]) -> str:
    return str(arg or cfg.get("timeframe") or DEFAULT_TF)


def resolve_min_quality(cfg: Mapping[str, Any], arg: Optional[float]) -> float:
    if arg is not None:
        return float(arg)
    smc = cfg.get("smc") or {}
    return float(smc.get("min_quality", DEFAULT_MIN_QUALITY))


def htf_rule(base_tf: str, htf_tf: str) -> Optional[str]:
    """Yuqori oyna uchun pandas qoidasi (bazadan yuqori bo'lmasa ``None``)."""
    base, high = _TF_MINUTES.get(base_tf), _TF_MINUTES.get(htf_tf)
    if base is None or high is None or high <= base:
        return None
    return _PANDAS_RULE[htf_tf]


# ----------------------------------------------------------------------------------
# Ma'lumot yuklovchilar
# ----------------------------------------------------------------------------------
def csv_name(symbol: str) -> str:
    """Simvoldan xavfsiz fayl nomi: faqat harf/raqam/_-, papkadan chiqib ketmaydi."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", symbol.strip()).strip("_")
    return f"{cleaned}.csv"


def _apply_since(df: Any, since: Optional[str]) -> Any:
    if since:
        return df[df.index >= pd.Timestamp(since, tz="UTC")]
    return df


def load_csv(directory: str, symbol: str, since: Optional[str] = None) -> Optional[Any]:
    path = os.path.join(directory, csv_name(symbol))
    if not os.path.isfile(path):
        return None
    df = bt.normalize_ohlcv(pd.read_csv(path))
    return _apply_since(df, since)


def load_yahoo(symbol: str, tf: str, max_bars: int) -> Optional[Any]:
    """Jonli bot bilan bir xil qatlam: ``utils.exchange`` (yfinance)."""
    from utils import exchange

    period = exchange.PERIOD_DAYS.get(tf)
    if period is None:
        return None
    raw = exchange._fetch_sync(exchange._to_yahoo(symbol), tf, period, max_bars)
    if raw is None:
        return None
    raw = exchange.drop_unclosed(raw, tf, datetime.now(timezone.utc))
    return bt.normalize_ohlcv(raw)


def load_ccxt(
    symbol: str, tf: str, since: Optional[str], max_bars: int
) -> Optional[Any]:
    """Binance ochiq OHLCV (kalit kerak emas), sahifalab yuklanadi."""
    import ccxt

    exchange = ccxt.binance({"enableRateLimit": True})
    step = exchange.parse_timeframe(tf) * 1000
    if since:
        cursor = int(pd.Timestamp(since, tz="UTC").timestamp() * 1000)
    else:
        cursor = int(datetime.now(timezone.utc).timestamp() * 1000) - max_bars * step
    rows: List[Any] = []
    while len(rows) < max_bars:
        batch = exchange.fetch_ohlcv(symbol, tf, since=cursor, limit=1000)
        if not batch:
            break
        rows.extend(batch)
        nxt = batch[-1][0] + step
        if nxt <= cursor:
            break
        cursor = nxt
    if not rows:
        return None
    frame = pd.DataFrame(
        rows, columns=["timestamp", "open", "high", "low", "close", "volume"]
    )
    df = bt.normalize_ohlcv(frame).iloc[:-1]
    return df.tail(max_bars)


def load_symbol(symbol: str, tf: str, args: argparse.Namespace) -> Optional[Any]:
    if args.source == "csv":
        return load_csv(args.csv_dir, symbol, args.since)
    if args.source == "ccxt":
        return load_ccxt(symbol, tf, args.since, args.max_bars)
    return load_yahoo(symbol, tf, args.max_bars)


# ----------------------------------------------------------------------------------
# Indikator va hisobot
# ----------------------------------------------------------------------------------
def default_generate_factory(cfg: Mapping[str, Any], tf: str) -> Callable[..., Any]:
    """Jonli botdagi ``GeminiIndicator.generate_signal`` ni ``generate`` ga o'raydi."""
    from core.indicator import GeminiIndicator

    indicator = GeminiIndicator(dict(cfg))

    def generate(window: Any, symbol: str, htf: Any) -> Any:
        return indicator.generate_signal(window, symbol, tf, 0, htf_df=htf)

    return generate


def write_trades_csv(
    path: str, results: Mapping[str, bt.CollectResult], cost: float
) -> int:
    """Savdolar ro'yxatini CSV ga yozadi (maxfiy ma'lumot yo'q); qatorlar soni."""
    fields = [
        "symbol",
        "direction",
        "signal_time",
        "entry",
        "sl",
        "tp1",
        "quality",
        "kind",
        "exit_price",
        "bars_held",
        "r_gross",
        "r_net",
    ]
    count = 0
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for res in results.values():
            for t in res.trades:
                writer.writerow(
                    {
                        "symbol": t.symbol,
                        "direction": t.direction,
                        "signal_time": t.signal_time.isoformat(),
                        "entry": t.entry,
                        "sl": t.sl,
                        "tp1": t.tp1,
                        "quality": t.quality,
                        "kind": t.kind,
                        "exit_price": t.exit_price,
                        "bars_held": t.bars_held,
                        "r_gross": round(t.r_gross, 6),
                        "r_net": round(t.r_net(cost), 6),
                    }
                )
                count += 1
    return count


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    generate_factory: Optional[GenerateFactory] = None,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
    except ValueError as exc:
        print(f"Sozlama xatosi: {exc}")
        return 2
    symbols = resolve_symbols(cfg, args.symbols)
    if not symbols:
        print("Instrumentlar berilmagan: --symbols yoki sozlamadagi symbols kerak.")
        return 2
    tf = resolve_timeframe(cfg, args.tf)
    min_quality = resolve_min_quality(cfg, args.min_quality)
    htf_tf = resolve_htf(tf, cfg.get("mtf"))
    rule = htf_rule(tf, htf_tf)
    generate = (generate_factory or default_generate_factory)(cfg, tf)

    results: Dict[str, bt.CollectResult] = {}
    missing: List[str] = []
    for symbol in symbols:
        df = load_symbol(symbol, tf, args)
        if df is None or len(df) < args.window + args.max_hold + 1:
            missing.append(symbol)
            results[symbol] = bt.CollectResult()
            continue
        htf_df = bt.resample_ohlc(df, rule) if rule else None
        results[symbol] = bt.collect_trades(
            df,
            symbol,
            generate,
            htf_df,
            window=args.window,
            max_hold=args.max_hold,
            cooldown_bars=args.cooldown,
            min_quality=min_quality,
            htf_tail=HTF_FETCH_LIMIT,
        )
    if len(missing) == len(symbols):
        print(
            "Hech bir instrument uchun yetarli ma'lumot yo'q: "
            + ", ".join(missing)
            + f" (kamida {args.window + args.max_hold + 1} sham kerak)."
        )
        return 2
    htf_label = htf_tf if rule else "yo'q"
    meta = {
        "manba": args.source,
        "oyna": f"{tf} (HTF {htf_label})",
        "min sifat": f"{min_quality:g}",
        "max ushlab turish": f"{args.max_hold} sham",
    }
    report = bt.build_report(
        results,
        args.cost_bps,
        first_frac=args.split,
        n_future=args.trades,
        risk_pct=args.risk_pct,
        seed=args.seed,
        meta=meta,
    )
    print(report)
    for symbol in missing:
        print(f"{symbol}: ma'lumot yo'q yoki juda qisqa (o'tkazib yuborildi)")
    if args.csv_out:
        written = write_trades_csv(args.csv_out, results, args.cost_bps)
        print(f"Savdolar ro'yxati: {written} qator yozildi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
