"""MT5 yopilgan bitimlarini PENDING signallarga bog'lash (sof funksiyalar).

Nega kerak: virtual monitor (`utils/outcome.py`) faqat signalning ASL SL/TP1 darajasini
tekshiradi. Foydalanuvchi yangilikdan keyin SL ni qo'lda o'zgartirib, bitim MT5 da
zarar (yoki foyda) bilan yopilgan bo'lsa, narx asl SL/TP1 ga tegmasligi mumkin va signal
abadiy PENDING qoladi. Bu modul MT5 deal tarixidan HAQIQIY natijani oladi.

MetaTrader5 kutubxonasiga bog'liq emas: deallar `type/entry/time/price/volume/profit/
swap/commission/fee/position_id/symbol` maydonli oddiy obyektlar.

Vaqt: MT5 deal vaqti — BROKER SERVER vaqti (UTC emas). `estimate_server_offset` uni
taxminan aniqlaydi; aniqlanmasa `server_offset_sec=None` bilan kengroq oyna ishlatiladi.
"""

import re
from collections import namedtuple
from typing import Iterable, List, Optional, Sequence, Set, Tuple

DEAL_TYPE_BUY = 0
DEAL_TYPE_SELL = 1
DEAL_ENTRY_IN = 0
CLOSING_ENTRIES = (1, 2, 3)  # OUT, INOUT, OUT_BY

MAX_SIGNAL_AGE_SEC = 48 * 3600  # monitor shu muddatdan keyin signalni EXPIRED qiladi
UNKNOWN_OFFSET_SLACK_SEC = 4 * 3600  # server vaqti noma'lum: yuqori chegarani kengaytirish
OPEN_BEFORE_SIGNAL_SEC = 300  # signaldan oldin ochilgan bitim bu signalniki emas
PRICE_TOLERANCE_R = 1.5  # kirish narxi signal kirishidan <= 1.5 risk masofasida bo'lsin
BREAKEVEN_EPS = 0.005  # $0.005 dan kichik natija: nol

ClosedPosition = namedtuple(
    "ClosedPosition",
    "position_id symbol side open_time open_price close_time close_price pnl volume",
)


# ── Symbol ───────────────────────────────────────────────────────────────────
def _canon(symbol) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(symbol or "").upper())


def symbols_match(signal_symbol, broker_symbol) -> bool:
    """'EUR/USD' ≈ 'EURUSD', 'EURUSDm', 'EURUSD.r' (broker qo'shimchalari bilan)."""
    a, b = _canon(signal_symbol), _canon(broker_symbol)
    if len(a) < 6 or len(b) < 6:
        return False
    return a == b or b.startswith(a) or a.startswith(b)


# ── Deallar -> yopilgan pozitsiyalar ─────────────────────────────────────────
def _deal_pnl(d) -> float:
    return sum(
        float(getattr(d, attr, 0.0) or 0.0)
        for attr in ("profit", "swap", "commission", "fee")
    )


def _wavg(pairs: Sequence[Tuple[float, float]]) -> float:
    """[(narx, hajm)] bo'yicha hajm-vaznli o'rtacha narx."""
    vol = sum(v for _, v in pairs)
    if vol <= 0:
        return pairs[0][0] if pairs else 0.0
    return sum(p * v for p, v in pairs) / vol


def build_closed_positions(
    deals: Iterable, open_position_ids: Iterable[int] = ()
) -> List[ClosedPosition]:
    """Deallarni pozitsiya bo'yicha guruhlab, TO'LIQ yopilgan pozitsiyalarni beradi.

    Qisman yopishlar bitta pozitsiya (yopish narxi — hajm-vaznli o'rtacha). Depozit/yechish,
    hali ochiq pozitsiyalar va ochilish deali oynadan tashqarida qolganlar tashlanadi.
    """
    open_ids = {int(x) for x in open_position_ids}
    groups: dict = {}
    for d in deals:
        if int(getattr(d, "type", -1)) not in (DEAL_TYPE_BUY, DEAL_TYPE_SELL):
            continue
        pid = int(getattr(d, "position_id", 0) or 0)
        if pid == 0 or pid in open_ids:
            continue
        g = groups.setdefault(pid, {"in": [], "out": [], "pnl": 0.0, "sym": ""})
        g["pnl"] += _deal_pnl(d)
        g["sym"] = g["sym"] or str(getattr(d, "symbol", "") or "")
        entry = int(getattr(d, "entry", -1))
        price = float(getattr(d, "price", 0.0) or 0.0)
        vol = float(getattr(d, "volume", 0.0) or 0.0)
        t = float(getattr(d, "time", 0) or 0)
        if entry == DEAL_ENTRY_IN:
            g["in"].append((t, price, vol, int(d.type)))
        elif entry in CLOSING_ENTRIES:
            g["out"].append((t, price, vol))

    result: List[ClosedPosition] = []
    for pid, g in groups.items():
        if not g["in"] or not g["out"]:
            continue
        ins, outs = sorted(g["in"]), sorted(g["out"])
        side = "BUY" if ins[0][3] == DEAL_TYPE_BUY else "SELL"
        result.append(
            ClosedPosition(
                position_id=pid,
                symbol=g["sym"],
                side=side,
                open_time=ins[0][0],
                open_price=_wavg([(p, v) for _, p, v, _ in ins]),
                close_time=outs[-1][0],
                close_price=_wavg([(p, v) for _, p, v in outs]),
                pnl=g["pnl"],
                volume=sum(v for _, _, v, _ in ins),
            )
        )
    result.sort(key=lambda p: p.close_time)
    return result


# ── Signalga moslash ─────────────────────────────────────────────────────────
def match_signal(
    sig: dict,
    positions: Iterable[ClosedPosition],
    claimed: Set[int],
    server_offset_sec: Optional[int] = 0,
) -> Optional[ClosedPosition]:
    """Signalga mos yopilgan MT5 pozitsiyasi (yoki None).

    Shartlar: bir xil symbol va yo'nalish; pozitsiya signaldan keyin (<= 48 soat) ochilgan;
    kirish narxi signal kirishiga yaqin (<= 1.5 asl-risk); boshqa signalga bog'lanmagan.
    Bir nechta nomzod bo'lsa — eng erta ochilgani. `server_offset_sec=None` — server
    vaqti noma'lum: deal vaqti UTC dan oldinda deb faraz qilinib, yuqori chegara kengayadi.
    """
    entry, sl = sig.get("entry"), sig.get("sl")
    if entry is None or sl is None or sig.get("ts") is None:
        return None
    risk = abs(float(entry) - float(sl))
    if risk <= 0:
        return None
    ts = float(sig["ts"])
    side = str(sig.get("direction", "")).upper()

    if server_offset_sec is None:
        lo = ts - OPEN_BEFORE_SIGNAL_SEC
        hi = ts + MAX_SIGNAL_AGE_SEC + UNKNOWN_OFFSET_SLACK_SEC
        shift = 0
    else:
        lo = ts - OPEN_BEFORE_SIGNAL_SEC
        hi = ts + MAX_SIGNAL_AGE_SEC
        shift = int(server_offset_sec)

    best = None
    for p in positions:
        if p.position_id in claimed or p.side != side:
            continue
        if not symbols_match(sig.get("symbol"), p.symbol):
            continue
        opened = p.open_time - shift
        if not (lo <= opened <= hi):
            continue
        if abs(p.open_price - float(entry)) > PRICE_TOLERANCE_R * risk:
            continue
        if best is None or p.open_time < best.open_time:
            best = p
    return best


# ── Natija ───────────────────────────────────────────────────────────────────
def classify(
    sig: dict, pos: ClosedPosition, breakeven_eps: float = BREAKEVEN_EPS
) -> Tuple[str, float]:
    """(natija nomi, R). Nom — pul natijasi bo'yicha; R — asl risk masofasiga nisbatan.

    Foydalanuvchi SL ni siljitgan bo'lsa ham R haqiqiy yopilish narxidan hisoblanadi.
    """
    if pos.pnl > breakeven_eps:
        label = "WIN (MT5)"
    elif pos.pnl < -breakeven_eps:
        label = "LOSS (MT5)"
    else:
        label = "BE (MT5)"
    risk = abs(float(sig["entry"]) - float(sig["sl"]))
    move = (
        pos.close_price - pos.open_price
        if pos.side == "BUY"
        else pos.open_price - pos.close_price
    )
    r = round(move / risk, 2) if risk > 0 else 0.0
    return label, r


# ── MT5 server vaqti ─────────────────────────────────────────────────────────
def estimate_server_offset(tick_time: float, now_utc: float) -> Optional[int]:
    """Broker server vaqtining UTC dan farqi (soniya), chorak soatga yaxlitlangan.

    Faqat YANGI tick ishonchli: farq chorak soat chegarasidan 2 daqiqadan ko'proq
    chetda bo'lsa (tick eski / bozor yopiq), None qaytadi.
    """
    diff = float(tick_time) - float(now_utc)
    rounded = round(diff / 900.0) * 900
    if abs(diff - rounded) > 120 or abs(rounded) > 14 * 3600:
        return None
    return int(rounded)


# ── Telegram belgisi ─────────────────────────────────────────────────────────
def result_icon(result) -> str:
    """'WIN', 'WIN (TP1)', 'LOSS (MT5)' ... -> belgi. Noma'lum natija: '•'."""
    r = str(result or "").strip().upper()
    if r.startswith("WIN") or r.startswith("TP"):
        return "✅"
    if r.startswith("LOSS") or r.startswith("SL"):
        return "❌"
    if r.startswith("SKIP"):
        return "⏭"
    if r.startswith("PENDING"):
        return "⏳"
    if r.startswith("BE"):
        return "➖"
    return "•"
