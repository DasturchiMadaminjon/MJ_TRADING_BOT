"""Foyda ehtimoli: formulalar, bootstrap va Monte-Karlo (sof funksiyalar).

Maqsad: "bot foyda ko'rish ehtimoli qancha?" savoliga HALOL, tekshiriladigan javob.

Yondashuv:
1. Zararsizlik win-rate: ``L / (W + L)`` (RR 1.5 uchun 40%, RR 2 uchun 33.3%).
2. Kutilma (expectancy, R birligida): ``p*W - (1-p)*L - xarajat``.
3. Binomial: n ta savdodan keyin jami R > 0 bo'lish ehtimoli (aniq formula).
4. Bootstrap: haqiqiy natijalardan qayta tanlab, "haqiqiy kutilma > 0" ehtimoli va
   95% ishonch oralig'i.
5. Monte-Karlo: kelajakdagi n ta savdo, kapitalning foizli risk bilan o'sishi,
   foyda ehtimoli va drawdown limitiga (masalan 12%) yetish ehtimoli.

MUHIM CHEKLOVLAR (hisobotda ham chiqariladi):
- Hisob faqat BERILGAN natijalar kelajakda ham takrorlanadi degan farazga tayanadi.
  Bozor rejimi o'zgarsa, ehtimol ham o'zgaradi.
- Soya jurnalidagi R signal narxidan hisoblanadi: slippage va komissiya kirmagan.
  Shuning uchun ``cost_r`` (har savdo uchun R birligidagi xarajat) alohida beriladi.
- 30 tadan kam yopilgan signalda natija ishonchsiz ("yetarli emas").
- Bu prognoz yoki moliyaviy maslahat emas, foyda kafolati ham emas.
"""

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

__all__ = [
    "breakeven_win_rate",
    "expectancy_r",
    "wilson_interval",
    "prob_profit",
    "bootstrap_summary",
    "simulate_equity",
    "assess",
    "format_text",
    "scenario_table",
    "format_scenario_text",
    "MIN_RELIABLE_TRADES",
]

MIN_RELIABLE_TRADES = 30
_CHUNK_CELLS = 2_000_000  # bir vaqtda xotirada ushlanadigan tanlanma soni
_EPS = 1e-9
_LEVEL_UNKNOWN = "yetarli emas"
_LEVEL_HIGH = "yuqori"
_LEVEL_MID = "o'rta"
_LEVEL_LOW = "past"


def _finite(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _positive(name: str, value: Any) -> float:
    number = _finite(value)
    if number is None or number <= 0:
        raise ValueError(f"{name} musbat son bo'lishi kerak: {value!r}")
    return number


def _clean(values: Optional[Iterable[Any]]) -> List[float]:
    out: List[float] = []
    for item in values or []:
        number = _finite(item)
        if number is not None:
            out.append(number)
    return out


# ----------------------------------------------------------------------------------
# Oddiy formulalar
# ----------------------------------------------------------------------------------
def breakeven_win_rate(win_r: float, loss_r: float = 1.0) -> float:
    """Zararsizlik win-rate: shu darajada kutilma 0 (xarajatsiz). L / (W + L)."""
    win = _positive("win_r", win_r)
    loss = _positive("loss_r", loss_r)
    return loss / (win + loss)


def expectancy_r(
    p: float, win_r: float, loss_r: float = 1.0, cost_r: float = 0.0
) -> float:
    """Bitta savdoning kutilgan natijasi (R): p*W - (1-p)*L - xarajat."""
    return p * win_r - (1.0 - p) * loss_r - cost_r


def wilson_interval(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """Win-rate uchun Wilson ishonch oralig'i (standart 95%). n=0 -> (0, 1)."""
    if n <= 0:
        return 0.0, 1.0
    w = min(max(int(wins), 0), int(n))
    phat = w / n
    denom = 1.0 + z * z / n
    centre = (phat + z * z / (2.0 * n)) / denom
    half = z * math.sqrt(phat * (1.0 - phat) / n + z * z / (4.0 * n * n)) / denom
    low = 0.0 if w == 0 else max(0.0, centre - half)
    high = 1.0 if w == n else min(1.0, centre + half)
    return low, high


def prob_profit(
    n: int, p: float, win_r: float, loss_r: float = 1.0, cost_r: float = 0.0
) -> float:
    """n ta savdodan keyin jami natija > 0 bo'lish ehtimoli (aniq binomial yig'indi).

    Har savdo: ehtimol ``p`` bilan +win_r, aks holda -loss_r; har savdodan cost_r
    ayriladi.
    """
    trades = int(n)
    prob = _finite(p)
    if trades < 1 or prob is None or not 0.0 <= prob <= 1.0:
        raise ValueError(f"n>=1 va 0<=p<=1 bo'lishi kerak: n={n!r}, p={p!r}")
    win = _positive("win_r", win_r)
    loss = _positive("loss_r", loss_r)
    cost = _finite(cost_r)
    if cost is None:
        raise ValueError(f"cost_r son bo'lishi kerak: {cost_r!r}")
    if prob == 0.0:
        return 0.0
    if prob == 1.0:
        return 1.0 if trades * (win - cost) > _EPS else 0.0
    log_p, log_q = math.log(prob), math.log1p(-prob)
    log_fact = math.lgamma(trades + 1)
    total = 0.0
    for k in range(trades + 1):
        if k * win - (trades - k) * loss - trades * cost <= _EPS:
            continue
        log_pmf = (
            log_fact
            - math.lgamma(k + 1)
            - math.lgamma(trades - k + 1)
            + k * log_p
            + (trades - k) * log_q
        )
        total += math.exp(log_pmf)
    return min(1.0, total)


# ----------------------------------------------------------------------------------
# Bootstrap va Monte-Karlo
# ----------------------------------------------------------------------------------
def bootstrap_summary(
    values: Optional[Sequence[Any]], iterations: int = 2000, seed: Optional[int] = None
) -> Dict[str, Any]:
    """R natijalaridan qayta tanlab o'rtacha (kutilma) taqsimotini baholaydi.

    Qaytaradi: n, mean_r, ci_low, ci_high (95%), prob_positive (haqiqiy kutilma > 0
    bo'lish ehtimoli). Ma'lumot bo'lmasa: n=0 va qolganlari None.
    """
    data = np.asarray(_clean(values), dtype=float)
    n = int(data.size)
    if n == 0:
        return {
            "n": 0,
            "mean_r": None,
            "ci_low": None,
            "ci_high": None,
            "prob_positive": None,
        }
    iters = max(1, int(iterations))
    rng = np.random.default_rng(seed)
    chunk = max(1, _CHUNK_CELLS // n)
    means = np.empty(iters)
    for start in range(0, iters, chunk):
        size = min(chunk, iters - start)
        picks = rng.integers(0, n, size=(size, n))
        means[start : start + size] = data[picks].mean(axis=1)
    return {
        "n": n,
        "mean_r": round(float(data.mean()), 4),
        "ci_low": round(float(np.percentile(means, 2.5)), 4),
        "ci_high": round(float(np.percentile(means, 97.5)), 4),
        "prob_positive": round(float((means > _EPS).mean()), 4),
    }


def simulate_equity(
    r_values: Optional[Sequence[Any]],
    n_trades: int,
    risk_pct: float,
    trials: int = 2000,
    seed: Optional[int] = None,
    dd_limit_pct: float = 12.0,
) -> Dict[str, Any]:
    """Kelajakdagi ``n_trades`` ta savdoni Monte-Karlo bilan simulyatsiya qiladi.

    Har savdo: kapital ``(1 + risk_pct/100 * R)`` marta o'zgaradi, R tarixiy
    natijalardan qaytarib tanlanadi. Qaytaradi: prob_profit (oxirida kapital >
    boshlang'ich),
    prob_dd_limit (yo'lda pikdan ``dd_limit_pct`` % pasayish kamida bir marta bo'lgan;
    simulyatsiya to'xtatilmaydi), median/5%/95% daromad (%).
    """
    data = np.asarray(_clean(r_values), dtype=float)
    trades = int(n_trades)
    risk = _finite(risk_pct)
    if data.size == 0:
        raise ValueError("R natijalari bo'sh.")
    if trades < 1:
        raise ValueError("n_trades >= 1 bo'lishi kerak.")
    if risk is None or not 0.0 < risk <= 100.0:
        raise ValueError(f"risk_pct (0, 100] oralig'ida bo'lishi kerak: {risk_pct!r}")
    runs = max(1, int(trials))
    limit = _finite(dd_limit_pct) or 0.0
    rng = np.random.default_rng(seed)
    frac = risk / 100.0
    chunk = max(1, _CHUNK_CELLS // trades)
    finals: List[np.ndarray] = []
    max_dds: List[np.ndarray] = []
    for start in range(0, runs, chunk):
        size = min(chunk, runs - start)
        draws = data[rng.integers(0, data.size, size=(size, trades))]
        factors = np.maximum(0.0, 1.0 + frac * draws)
        equity = np.concatenate(
            [np.ones((size, 1)), np.cumprod(factors, axis=1)], axis=1
        )
        peak = np.maximum.accumulate(equity, axis=1)
        max_dds.append((1.0 - equity / peak).max(axis=1))
        finals.append(equity[:, -1])
    final = np.concatenate(finals)
    max_dd = np.concatenate(max_dds)
    returns = (final - 1.0) * 100.0
    hit = float((max_dd * 100.0 >= limit - _EPS).mean()) if limit > 0 else 0.0
    return {
        "trials": runs,
        "n_trades": trades,
        "risk_pct": risk,
        "dd_limit_pct": limit,
        "prob_profit": round(float((final > 1.0 + _EPS).mean()), 4),
        "prob_dd_limit": round(hit, 4),
        "median_return_pct": round(float(np.median(returns)), 2),
        "p05_return_pct": round(float(np.percentile(returns, 5)), 2),
        "p95_return_pct": round(float(np.percentile(returns, 95)), 2),
    }


# ----------------------------------------------------------------------------------
# To'liq baholash
# ----------------------------------------------------------------------------------
def _level(n: int, prob_positive: Optional[float]) -> str:
    if n < MIN_RELIABLE_TRADES or prob_positive is None:
        return _LEVEL_UNKNOWN
    if prob_positive >= 0.90:
        return _LEVEL_HIGH
    if prob_positive >= 0.60:
        return _LEVEL_MID
    return _LEVEL_LOW


def _mean(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 4) if values else None


def assess(
    r_values: Optional[Sequence[Any]],
    n_future: int = 100,
    risk_pct: float = 1.0,
    seed: Optional[int] = None,
    iterations: int = 2000,
    trials: int = 2000,
    dd_limit_pct: float = 12.0,
    cost_r: float = 0.0,
) -> Dict[str, Any]:
    """Yopilgan savdolar R ro'yxatidan to'liq hisobot (lug'at).

    ``cost_r`` har savdodan ayiriladi (spred+komissiya+slippage, R birligida).
    ``level``: yuqori | o'rta | past | yetarli emas (30 tadan kam) - bootstrap
    ``prob_positive`` ga ko'ra (>=90% yuqori, >=60% o'rta).
    """
    cost = _finite(cost_r) or 0.0
    values = [v - cost for v in _clean(r_values)]
    n = len(values)
    wins_r = [v for v in values if v > 0]
    losses_r = [-v for v in values if v < 0]
    wins = len(wins_r)
    win_rate = wins / n if n else None
    avg_win = _mean(wins_r)
    avg_loss = _mean(losses_r)
    out: Dict[str, Any] = {
        "n": n,
        "wins": wins,
        "losses": len(losses_r),
        "win_rate": None if win_rate is None else round(win_rate, 4),
        "win_rate_ci": tuple(round(x, 4) for x in wilson_interval(wins, n)),
        "avg_win_r": avg_win,
        "avg_loss_r": avg_loss,
        "expectancy_r": _mean(values),
        "cost_r": cost,
        "breakeven_win_rate": None,
        "prob_profit_binomial": None,
        "prob_profit_pessimistic": None,
        "n_future": int(n_future),
        "risk_pct": risk_pct,
        "bootstrap": bootstrap_summary(values, iterations, seed),
        "simulation": None,
    }
    out["level"] = _level(n, out["bootstrap"]["prob_positive"])
    if n == 0:
        out["note"] = (
            "Yopilgan signal yo'q: ehtimolni hisoblash uchun ma'lumot yetarli emas. "
            f"Kamida {MIN_RELIABLE_TRADES} ta yopilgan signal kerak."
        )
        return out

    loss_unit = avg_loss if avg_loss else 1.0  # SL = 1R (ta'rif bo'yicha)
    if avg_win:
        out["breakeven_win_rate"] = round(breakeven_win_rate(avg_win, loss_unit), 4)
        out["prob_profit_binomial"] = round(
            prob_profit(int(n_future), win_rate, avg_win, loss_unit), 4
        )
        low_rate = out["win_rate_ci"][0]
        out["prob_profit_pessimistic"] = round(
            prob_profit(int(n_future), low_rate, avg_win, loss_unit), 4
        )
    else:
        out["prob_profit_binomial"] = 0.0
        out["prob_profit_pessimistic"] = 0.0
    out["simulation"] = simulate_equity(
        values, n_future, risk_pct, trials, seed, dd_limit_pct
    )
    if n < MIN_RELIABLE_TRADES:
        out["note"] = (
            f"Namuna {n} ta (<{MIN_RELIABLE_TRADES}): natija ishonchsiz. "
            "Raqamlar faqat yo'nalish uchun, xulosa qilmang."
        )
    else:
        out["note"] = (
            f"Namuna {n} ta. Ehtimol o'tmish natijalari takrorlanadi degan farazga "
            "tayanadi; bozor o'zgarsa, u ham o'zgaradi."
        )
    return out


def _pct(value: Optional[float]) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def format_text(report: Dict[str, Any]) -> str:
    """``assess`` natijasini o'qiladigan matnga aylantiradi (halol cheklovlar bilan)."""
    n = report["n"]
    lines = [
        "FOYDA EHTIMOLI HISOBOTI",
        f"Yopilgan signallar: {n} ta "
        f"(g'alaba {report['wins']}, zarar {report['losses']})",
        f"Baho darajasi: {report['level']}",
    ]
    if n:
        low, high = report["win_rate_ci"]
        lines += [
            f"Win-rate: {_pct(report['win_rate'])} "
            f"(95% oraliq {_pct(low)} .. {_pct(high)})",
            f"O'rtacha g'alaba: {report['avg_win_r']}R, "
            f"o'rtacha zarar: {report['avg_loss_r']}R",
            f"Zararsizlik win-rate: {_pct(report['breakeven_win_rate'])}",
            f"Kutilma (expectancy): {report['expectancy_r']}R / savdo "
            f"(xarajat {report['cost_r']}R hisobga olingan)",
        ]
        boot = report["bootstrap"]
        lines.append(
            "Haqiqiy kutilma > 0 bo'lish ehtimoli (bootstrap): "
            f"{_pct(boot['prob_positive'])}; "
            f"95% oraliq {boot['ci_low']}R .. {boot['ci_high']}R"
        )
        lines.append(
            f"Keyingi {report['n_future']} ta savdoda foyda ehtimoli: "
            f"{_pct(report['prob_profit_binomial'])} (binomial), "
            f"pessimistik {_pct(report['prob_profit_pessimistic'])}"
        )
        sim = report["simulation"]
        if sim:
            lines.append(
                f"Monte-Karlo (risk {sim['risk_pct']:g}% / savdo, "
                f"{sim['trials']} yo'l): "
                f"foyda {_pct(sim['prob_profit'])}, "
                f"{sim['dd_limit_pct']:g}% drawdownga "
                f"yetish {_pct(sim['prob_dd_limit'])}; daromad median "
                f"{sim['median_return_pct']}% (5%..95%: {sim['p05_return_pct']}% .. "
                f"{sim['p95_return_pct']}%)"
            )
    lines.append(report["note"])
    lines.append(
        "Bu o'tmish ma'lumotiga tayangan baho: prognoz ham, moliyaviy maslahat ham, "
        "foyda kafolati ham emas."
    )
    return "\n".join(lines)


# ----------------------------------------------------------------------------------
# Stsenariy jadvali (ma'lumot kerak emas, faqat formula)
# ----------------------------------------------------------------------------------
DEFAULT_WIN_RATES = (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60)
DEFAULT_HORIZONS = (30, 100, 300)


def scenario_table(
    rr: float = 1.5,
    win_rates: Sequence[float] = DEFAULT_WIN_RATES,
    n_trades: Sequence[int] = DEFAULT_HORIZONS,
    loss_r: float = 1.0,
    cost_r: float = 0.0,
) -> List[Dict[str, Any]]:
    """Win-rate bo'yicha: kutilma (R) va n ta savdodan keyin foyda ehtimoli."""
    win = _positive("rr", rr)
    loss = _positive("loss_r", loss_r)
    rows = []
    for rate in win_rates:
        rows.append(
            {
                "win_rate": float(rate),
                "breakeven_win_rate": breakeven_win_rate(win, loss),
                "expectancy_r": expectancy_r(float(rate), win, loss, cost_r),
                "prob_profit": {
                    int(n): prob_profit(int(n), float(rate), win, loss, cost_r)
                    for n in n_trades
                },
            }
        )
    return rows


def format_scenario_text(table: List[Dict[str, Any]], rr: float) -> str:
    """Stsenariy jadvalini matn (jadval) ko'rinishida chiqaradi."""
    horizons = sorted(table[0]["prob_profit"]) if table else []
    head = f"{'Win-rate':>9} {'Kutilma R':>10} " + " ".join(
        f"{f'{n} savdo':>10}" for n in horizons
    )
    lines = [
        (
            f"STSENARIY JADVALI (RR = 1:{rr:g}, zararsizlik win-rate "
            f"{table[0]['breakeven_win_rate'] * 100:.1f}%)"
            if table
            else "STSENARIY JADVALI"
        ),
        head,
    ]
    for row in table:
        cells = " ".join(f"{row['prob_profit'][n] * 100:>9.1f}%" for n in horizons)
        lines.append(
            f"{row['win_rate'] * 100:>8.1f}% {row['expectancy_r']:>+10.3f} {cells}"
        )
    lines.append(
        "Ustunlar: n ta savdodan keyin jami natija > 0 bo'lish ehtimoli. "
        "Bu formula natijasi, kafolat emas."
    )
    return "\n".join(lines)
