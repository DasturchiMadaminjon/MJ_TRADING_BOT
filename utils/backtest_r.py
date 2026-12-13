"""Halol R-asosli backtest: signal -> natija (R) -> kutilma va ishonch oralig'i.

Nima uchun kerak: "win-rate necha foiz" savoli foyda haqida deyarli hech narsa
aytmaydi. Foyda R-natijaga (g'alaba kattaligi / zarar kattaligi), xarajatga va
namuna hajmiga bog'liq. Bu modul eski ``backtest_100_signals.py`` kamchiliklarini
tuzatadi:

- natija R birligida (TP = +RR, SL = -1R); timeout "g'alaba" sanalmaydi, u
  yopilish narxi bo'yicha (mark-to-market) R oladi;
- SL va TP bir shamda ham tegilsa SL deb olinadi (soya jurnali bilan bir xil);
- bir vaqtda BITTA savdo: yopilmaguncha yangi signal olinmaydi, shuning uchun
  ketma-ket shamlarda bir xil setup qayta sanalmaydi (namunalar bog'liq emas);
- xarajat (komissiya + spred + slippage) bazis punktida beriladi va har savdoda
  SL masofasiga qarab R ga o'tkaziladi (tor SL da xarajat R da kattaroq);
- yuqori oyna (HTF) faqat YOPILGAN shamlardan olinadi: look-ahead yo'q;
- natija vaqt bo'yicha ikki yarimga bo'linib barqarorligi tekshiriladi.

Modul sof funksiyalardan iborat: tarmoq, Telegram va fayl kerak emas.
CLI: ``scripts/backtest_r.py``.

CHEKLOV (hisobotda ham chiqadi): bu o'tmish ma'lumotiga tayangan baho. Parametrlar
shu ma'lumotda tanlangan bo'lsa, natija ortiqcha yaxshi chiqadi. U prognoz ham,
moliyaviy maslahat ham, foyda kafolati ham emas.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from utils import profit_probability as pp
from utils.shadow_journal import compute_r

__all__ = [
    "TP",
    "SL",
    "TIMEOUT",
    "Trade",
    "CollectResult",
    "make_trade",
    "resolve_trade",
    "bar_delta",
    "make_htf_slicer",
    "resample_ohlc",
    "normalize_ohlcv",
    "collect_trades",
    "split_chronological",
    "summarize",
    "verdict",
    "build_report",
    "VERDICT_INSUFFICIENT",
    "VERDICT_NO_EDGE",
    "VERDICT_UNSTABLE",
    "VERDICT_EDGE",
]

TP = "TP"
SL = "SL"
TIMEOUT = "TIMEOUT"
_KINDS = (TP, SL, TIMEOUT)
_OHLC = ("open", "high", "low", "close")

VERDICT_INSUFFICIENT = "YETARLI EMAS"
VERDICT_NO_EDGE = "USTUNLIK ISBOTLANMAGAN"
VERDICT_UNSTABLE = "BARQAROR EMAS"
VERDICT_EDGE = "USTUNLIK BELGISI BOR"

_VERDICT_TEXT = {
    VERDICT_INSUFFICIENT: (
        f"Yopilgan savdolar {pp.MIN_RELIABLE_TRADES} tadan kam: "
        "xulosa qilib bo'lmaydi. "
        "Ko'proq ma'lumot (uzoqroq davr yoki ko'proq instrument) kerak."
    ),
    VERDICT_NO_EDGE: (
        "Kutilma nolga teng yoki manfiy, yoki 95% oraliq nolni kesib o'tadi: "
        "strategiyada foyda ustunligi hozircha isbotlanmagan."
    ),
    VERDICT_UNSTABLE: (
        "Umumiy kutilma musbat, lekin yarimlardan biri manfiy: natija vaqtga bog'liq "
        "va ishonchsiz (bozor rejimiga sezgir bo'lishi mumkin)."
    ),
    VERDICT_EDGE: (
        "Kutilma musbat, 95% oraliq noldan yuqori va ikkala yarim ham musbat. Bu "
        "o'tmishdagi ustunlik belgisi; kelajakda takrorlanishi kafolat emas."
    ),
}


# ----------------------------------------------------------------------------------
# Savdo va R
# ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Trade:
    """Bitta yakunlangan savdo. ``risk_frac`` = |kirish - SL| / kirish."""

    symbol: str
    direction: str
    signal_time: pd.Timestamp
    entry: float
    sl: float
    tp1: float
    quality: float
    kind: str
    exit_price: float
    bars_held: int
    r_gross: float
    risk_frac: float

    def cost_r(self, cost_bps: float) -> float:
        """Aylana (kirish+chiqish) xarajat, bazis punktida, R birligida."""
        bps = float(cost_bps)
        if not math.isfinite(bps) or bps < 0:
            raise ValueError(
                f"cost_bps manfiy bo'lmagan son bo'lishi kerak: {cost_bps!r}"
            )
        return (bps / 10_000.0) / self.risk_frac

    def r_net(self, cost_bps: float) -> float:
        """Xarajat ayirilgan R."""
        return self.r_gross - self.cost_r(cost_bps)


def make_trade(
    *,
    symbol: str,
    direction: str,
    signal_time: pd.Timestamp,
    entry: float,
    sl: float,
    tp1: float,
    quality: float,
    kind: str,
    exit_price: float,
    bars_held: int,
) -> Trade:
    """Maydonlardan ``Trade`` yasaydi: R (``compute_r`` bilan) va risk ulushi."""
    if kind not in _KINDS:
        raise ValueError(f"kind {_KINDS} dan biri bo'lishi kerak: {kind!r}")
    side = str(direction).lower()
    if side not in ("buy", "sell"):
        raise ValueError(f"direction buy/sell bo'lishi kerak: {direction!r}")
    if not entry > 0:
        raise ValueError(f"entry musbat bo'lishi kerak: {entry!r}")
    r_gross = compute_r(side, entry, sl, exit_price)
    return Trade(
        symbol=str(symbol),
        direction=side,
        signal_time=signal_time,
        entry=float(entry),
        sl=float(sl),
        tp1=float(tp1),
        quality=float(quality),
        kind=kind,
        exit_price=float(exit_price),
        bars_held=int(bars_held),
        r_gross=r_gross,
        risk_frac=abs(float(entry) - float(sl)) / float(entry),
    )


def resolve_trade(
    direction: str, sl: float, tp1: float, future: Any, max_hold: int
) -> Optional[Tuple[str, float, int]]:
    """Signaldan KEYINGI shamlar bo'yicha natija: (kind, chiqish narxi, ushlab turish).

    Qoida soya jurnali (``utils.outcome``) bilan bir xil: har shamda avval SL, keyin TP
    tekshiriladi (bir shamda ikkalasi bo'lsa SL). ``max_hold`` shamda hal bo'lmasa:
    ``TIMEOUT`` va chiqish shu shamning yopilish narxida. Ma'lumot ``max_hold`` dan kam
    va hal bo'lmagan bo'lsa ``None`` (yakunlanmagan: hisobga olinmaydi).
    """
    hold = int(max_hold)
    if hold < 1:
        raise ValueError(f"max_hold >= 1 bo'lishi kerak: {max_hold!r}")
    count = min(len(future), hold)
    highs = future["high"].to_numpy(dtype=float)[:count]
    lows = future["low"].to_numpy(dtype=float)[:count]
    buy = str(direction).lower() == "buy"
    for k in range(count):
        hi, lo = highs[k], lows[k]
        if math.isnan(hi) or math.isnan(lo):
            continue
        hit_sl = lo <= sl if buy else hi >= sl
        hit_tp = hi >= tp1 if buy else lo <= tp1
        if hit_sl:
            return SL, float(sl), k + 1
        if hit_tp:
            return TP, float(tp1), k + 1
    if len(future) >= hold:
        return TIMEOUT, float(future["close"].to_numpy(dtype=float)[hold - 1]), hold
    return None


# ----------------------------------------------------------------------------------
# Ma'lumot: normallashtirish, resample, HTF
# ----------------------------------------------------------------------------------
def normalize_ohlcv(raw: Any) -> Any:
    """Turli manbalarni (ccxt, CSV, yfinance) bitta shaklga keltiradi.

    Natija: UTC DatetimeIndex (saralangan, takrorsiz), float ustunlar
    ``open high low close volume``. ``timestamp``/``time``/``date``/``datetime`` ustuni
    (epoch ms/s yoki matn) indeksga aylantiriladi. OHLC da NaN bor qatorlar tashlanadi.
    ``volume`` bo'lmasa 0 qo'yiladi.
    """
    df = raw.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    stamp = next(
        (c for c in ("timestamp", "time", "date", "datetime") if c in df.columns), None
    )
    if stamp is not None:
        values = df.pop(stamp)
        if pd.api.types.is_numeric_dtype(values):
            unit = "ms" if float(values.abs().max()) > 1e11 else "s"
            df.index = pd.DatetimeIndex(pd.to_datetime(values, unit=unit, utc=True))
        else:
            df.index = pd.DatetimeIndex(pd.to_datetime(values, utc=True))
    else:
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index, utc=True))
    missing = [c for c in _OHLC if c not in df.columns]
    if missing:
        raise ValueError(f"OHLC ustunlari yetishmaydi: {missing}")
    if "volume" not in df.columns:
        df["volume"] = 0.0
    df = df[list(_OHLC) + ["volume"]].astype(float)
    df = df.dropna(subset=list(_OHLC))
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def resample_ohlc(df: Any, rule: str) -> Any:
    """OHLC ni yuqori oynaga yig'adi (masalan '1h', '4h'); bo'sh davrlar tashlanadi."""
    out = df.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    return out.dropna(subset=list(_OHLC))


def bar_delta(df: Any) -> pd.Timedelta:
    """Sham davomiyligi: indeks farqlari medianasi (dam olish kunlariga bardoshli)."""
    idx = pd.DatetimeIndex(df.index)
    if len(idx) < 2:
        raise ValueError("Sham davomiyligini aniqlash uchun kamida 2 ta sham kerak.")
    return pd.Series(idx).diff().dropna().median()


def make_htf_slicer(
    htf_df: Any, tail: int = 250
) -> Callable[[pd.Timestamp], Optional[Any]]:
    """``t -> t gacha YOPILGAN oxirgi `tail` ta HTF sham`` (yo'q bo'lsa ``None``).

    HTF sham ochilish vaqti + davomiyligi <= t bo'lsagina ko'rinadi: shakllanayotgan
    sham hech qachon kirmaydi (look-ahead yo'q).
    """
    if htf_df is None or len(htf_df) < 2:
        return lambda _t: None
    idx = pd.DatetimeIndex(htf_df.index)
    closes = idx + bar_delta(htf_df)
    keep = max(1, int(tail))

    def slicer(t_close: pd.Timestamp) -> Optional[Any]:
        end = int(closes.searchsorted(pd.Timestamp(t_close), side="right"))
        if end == 0:
            return None
        return htf_df.iloc[max(0, end - keep) : end]

    return slicer


# ----------------------------------------------------------------------------------
# Signallarni yig'ish
# ----------------------------------------------------------------------------------
@dataclass
class CollectResult:
    """Bitta instrument bo'yicha yig'ish natijasi va hisoblagichlar."""

    trades: List[Trade] = field(default_factory=list)
    scanned: int = 0  # indikator chaqirilgan oynalar soni
    signals: int = 0  # sifat chegarasidan o'tgan signallar
    below_quality: int = 0
    invalid: int = 0  # SL/TP joylashuvi noto'g'ri signallar
    unfinished: int = 0  # ma'lumot tugagani uchun hal bo'lmagan (hisobga olinmadi)


def _valid_signal(sig: Any) -> bool:
    try:
        side = str(sig.direction).lower()
        entry, sl, tp1 = float(sig.entry), float(sig.sl), float(sig.tp1)
    except (AttributeError, TypeError, ValueError):
        return False
    if not all(math.isfinite(v) for v in (entry, sl, tp1)) or entry <= 0:
        return False
    if side == "buy":
        return sl < entry < tp1
    if side == "sell":
        return tp1 < entry < sl
    return False


def collect_trades(
    df: Any,
    symbol: str,
    generate: Callable[[Any, str, Optional[Any]], Optional[Any]],
    htf_df: Optional[Any] = None,
    *,
    window: int = 200,
    max_hold: int = 50,
    cooldown_bars: int = 0,
    min_quality: float = 75.0,
    htf_tail: int = 250,
) -> CollectResult:
    """Tarixiy shamlar bo'ylab signal yig'ib, har birini R-natijaga aylantiradi.

    ``generate(oyna, simvol, htf)`` signal obyekti (``direction entry sl tp1 quality``)
    yoki ``None`` qaytaradi; jonli botdagi ``GeminiIndicator.generate_signal`` ni shu
    shaklga o'rab beriladi. Oyna aynan oxirgi ``window`` ta sham (signal shamigacha
    shu shamni ham o'z ichiga oladi); kirish shu shamning yopilishida, natija keyingi
    shamlardan olinadi. Savdo yopilguncha (+ ``cooldown_bars``) yangi signal olinmaydi.
    """
    if int(window) < 1 or int(max_hold) < 1 or int(cooldown_bars) < 0:
        raise ValueError("window>=1, max_hold>=1, cooldown_bars>=0 bo'lishi kerak.")
    idx = pd.DatetimeIndex(df.index)
    if not (idx.is_monotonic_increasing and idx.is_unique):
        raise ValueError("Indeks vaqt bo'yicha o'suvchi va takrorsiz bo'lishi kerak.")
    result = CollectResult()
    total = len(df)
    if total < window + 1:
        return result
    delta = bar_delta(df)
    slicer = make_htf_slicer(htf_df, htf_tail)
    i = int(window)
    while i < total:
        view = df.iloc[i - window : i]
        t_close = view.index[-1] + delta
        result.scanned += 1
        sig = generate(view, symbol, slicer(t_close))
        if sig is None:
            i += 1
            continue
        if float(sig.quality) < min_quality:
            result.below_quality += 1
            i += 1
            continue
        result.signals += 1
        if not _valid_signal(sig):
            result.invalid += 1
            i += 1
            continue
        outcome = resolve_trade(
            sig.direction,
            float(sig.sl),
            float(sig.tp1),
            df.iloc[i : i + max_hold],
            max_hold,
        )
        if outcome is None:
            result.unfinished += 1
            break
        kind, exit_price, held = outcome
        result.trades.append(
            make_trade(
                symbol=symbol,
                direction=sig.direction,
                signal_time=t_close,
                entry=float(sig.entry),
                sl=float(sig.sl),
                tp1=float(sig.tp1),
                quality=float(sig.quality),
                kind=kind,
                exit_price=exit_price,
                bars_held=held,
            )
        )
        i += held + int(cooldown_bars)
    return result


# ----------------------------------------------------------------------------------
# Hisob
# ----------------------------------------------------------------------------------
def split_chronological(
    trades: Sequence[Trade], first_frac: float = 0.5
) -> Tuple[List[Trade], List[Trade]]:
    """Savdolarni signal vaqti bo'yicha saralab, ikki qismga bo'ladi."""
    frac = float(first_frac)
    if not 0.0 < frac < 1.0:
        raise ValueError(f"first_frac (0, 1) oralig'ida bo'lishi kerak: {first_frac!r}")
    ordered = sorted(trades, key=lambda t: t.signal_time)
    cut = int(round(len(ordered) * frac))
    return ordered[:cut], ordered[cut:]


def summarize(
    trades: Sequence[Trade],
    cost_bps: float,
    n_future: int = 100,
    risk_pct: float = 1.0,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """Savdolar yig'masi: turlar, yalpi kutilma va ``profit_probability.assess``."""
    net = [t.r_net(cost_bps) for t in trades]
    kinds = Counter(t.kind for t in trades)
    by_symbol: Dict[str, Dict[str, Any]] = {}
    for sym in sorted({t.symbol for t in trades}):
        values = [t.r_net(cost_bps) for t in trades if t.symbol == sym]
        by_symbol[sym] = {
            "n": len(values),
            "expectancy_r": float(np.mean(values)),
            "win_rate": sum(1 for v in values if v > 0) / len(values),
        }
    return {
        "n": len(trades),
        "cost_bps": float(cost_bps),
        "kinds": {k: kinds.get(k, 0) for k in _KINDS},
        "gross_expectancy_r": (
            float(np.mean([t.r_gross for t in trades])) if trades else None
        ),
        "avg_bars": float(np.mean([t.bars_held for t in trades])) if trades else None,
        "by_symbol": by_symbol,
        "report": pp.assess(net, n_future=n_future, risk_pct=risk_pct, seed=seed),
    }


def _positive(report: Mapping[str, Any]) -> bool:
    exp = report.get("expectancy_r")
    return bool(report.get("n")) and exp is not None and exp > 0


def verdict(
    all_report: Mapping[str, Any],
    first_report: Mapping[str, Any],
    second_report: Mapping[str, Any],
) -> str:
    """Konservativ xulosa: ustunlik faqat barqaror va oraliq noldan yuqori bo'lsa."""
    if all_report["n"] < pp.MIN_RELIABLE_TRADES:
        return VERDICT_INSUFFICIENT
    if not _positive(all_report):
        return VERDICT_NO_EDGE
    if not (_positive(first_report) and _positive(second_report)):
        return VERDICT_UNSTABLE
    ci_low = (all_report.get("bootstrap") or {}).get("ci_low")
    if ci_low is not None and ci_low > 0:
        return VERDICT_EDGE
    return VERDICT_NO_EDGE


_COST_NOTE = re.compile(r"\(xarajat [-+0-9.eE]+R hisobga olingan\)")


def _clarify_cost(text: str) -> str:
    """``format_text`` R larni xarajatsiz deb o'ylaydi; bizda R allaqachon sof."""
    return _COST_NOTE.sub("(R xarajat bilan sof qilingan)", text)


def _fmt(value: Optional[float], digits: int = 3) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def build_report(
    results: Mapping[str, CollectResult],
    cost_bps: float,
    *,
    first_frac: float = 0.5,
    n_future: int = 100,
    risk_pct: float = 1.0,
    seed: Optional[int] = None,
    meta: Optional[Mapping[str, Any]] = None,
) -> str:
    """Instrumentlar bo'yicha yig'ilgan natijalardan o'qiladigan hisobot matni."""
    all_trades = [t for res in results.values() for t in res.trades]
    first, second = split_chronological(all_trades, first_frac)
    whole = summarize(all_trades, cost_bps, n_future, risk_pct, seed)
    part1 = summarize(first, cost_bps, n_future, risk_pct, seed)
    part2 = summarize(second, cost_bps, n_future, risk_pct, seed)
    lines = ["BACKTEST (R-asosli, xarajat hisobga olingan)"]
    for key, value in (meta or {}).items():
        lines.append(f"  {key}: {value}")
    lines.append(
        f"Xarajat: {cost_bps:g} bps (aylana), R ga SL masofasiga qarab o'tkazilgan"
    )
    lines.append("")
    lines.append("Instrumentlar:")
    for sym, res in results.items():
        info = summarize(res.trades, cost_bps, n_future, risk_pct, seed)
        counters = (
            f"oyna {res.scanned}, signal {res.signals}, "
            f"past sifat {res.below_quality}, "
            f"noto'g'ri daraja {res.invalid}, yakunlanmagan {res.unfinished}"
        )
        if not res.trades:
            lines.append(f"  {sym}: savdo yo'q ({counters})")
            continue
        rep = info["report"]
        lines.append(
            f"  {sym}: savdo {info['n']}, win-rate {rep['win_rate'] * 100:.1f}%, "
            f"sof kutilma {_fmt(rep['expectancy_r'])}R ({counters})"
        )
    kinds = whole["kinds"]
    lines += [
        "",
        f"Jami savdo: {whole['n']} (TP {kinds[TP]}, SL {kinds[SL]}, "
        f"timeout {kinds[TIMEOUT]}); "
        f"o'rtacha ushlab turish {_fmt(whole['avg_bars'], 1)} sham",
        f"Yalpi kutilma (xarajatsiz): {_fmt(whole['gross_expectancy_r'])}R / savdo",
        "Eslatma: g'alaba/zarar sof R ishorasi bo'yicha sanaladi (timeout ham "
        "yopilish narxiga ko'ra); TP/SL/timeout soni yuqorida alohida.",
        "",
        _clarify_cost(pp.format_text(whole["report"])),
        "",
        f"Birinchi yarim (n={part1['n']}): sof kutilma "
        f"{_fmt(part1['report']['expectancy_r'])}R",
        f"Ikkinchi yarim (n={part2['n']}): sof kutilma "
        f"{_fmt(part2['report']['expectancy_r'])}R",
        "",
    ]
    final = verdict(whole["report"], part1["report"], part2["report"])
    lines += [
        f"XULOSA: {final}",
        _VERDICT_TEXT[final],
        "",
        "Cheklovlar: o'tmish ma'lumoti; parametrlar shu davrda tanlangan bo'lsa natija "
        "ortiqcha yaxshi chiqadi (boshqa davrda tekshiring); sham ichidagi tartib "
        "noma'lum (SL birinchi deb olingan); gap va slippage faqat xarajat orqali "
        "hisobga olingan. Bu prognoz ham, moliyaviy maslahat ham, foyda kafolati emas.",
    ]
    return "\n".join(lines)
