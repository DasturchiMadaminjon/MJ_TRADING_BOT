"""
GEMINI SMC TITAN V27.2 — Position Sizer
Balans va SL asosida optimal lot/coin miqdorini hisoblash.
Risk qoidasi: Har bir bitimda kapitalning max 2% si xavf ostida.
Lot pastga yaxlitlanadi (utils.lot_sizing bilan bir xil qoida): hajm hech qachon
rejalashtirilgan riskdan oshmaydi. Minimal lot ham sig'masa, lot 0 va below_min=True.
"""

from utils.lot_sizing import floor_to_step

# Har bir instrument uchun 1 ta birlik (lot/coin) harakat qiymatining USD'dagi qiymati
# Forex: 1 standart lot = 100,000 birlik; 1 pip = $10
# Gold: 1 standart lot = 100 oz; 1 pip = $1
# Crypto: 1 birlik = 1 coin (to'g'ridan-to'g'ri narx farqi)
INSTRUMENT_SPECS = {
    # GOLD
    'XAU/USD':  {'pip_size': 0.01, 'pip_value_per_lot': 1.0,  'min_lot': 0.01, 'unit': 'Lot'},
    'GOLD':     {'pip_size': 0.01, 'pip_value_per_lot': 1.0,  'min_lot': 0.01, 'unit': 'Lot'},
    # Major Forex
    'EUR/USD':  {'pip_size': 0.0001, 'pip_value_per_lot': 10.0, 'min_lot': 0.01, 'unit': 'Lot'},
    'GBP/USD':  {'pip_size': 0.0001, 'pip_value_per_lot': 10.0, 'min_lot': 0.01, 'unit': 'Lot'},
    'AUD/USD':  {'pip_size': 0.0001, 'pip_value_per_lot': 10.0, 'min_lot': 0.01, 'unit': 'Lot'},
    'NZD/USD':  {'pip_size': 0.0001, 'pip_value_per_lot': 10.0, 'min_lot': 0.01, 'unit': 'Lot'},
    # USD/CHF, USD/CAD: 1 lot = 10 CHF/CAD / pip; dollarga kurs bo'yicha o'tkaziladi.
    # pip_value_per_lot faqat entry <= 0 bo'lganda ishlatiladigan taxminiy qiymat.
    'USD/CHF':  {'pip_size': 0.0001, 'pip_value_per_lot': 12.5, 'pip_value_quote': 10.0,
                 'min_lot': 0.01, 'unit': 'Lot'},
    'USD/CAD':  {'pip_size': 0.0001, 'pip_value_per_lot': 7.3,  'pip_value_quote': 10.0,
                 'min_lot': 0.01, 'unit': 'Lot'},
    # USD/JPY: 1 lot = 1000 JPY / pip; dollarga kurs bo'yicha o'tkaziladi (pip_value_per_lot)
    'USD/JPY':  {'pip_size': 0.01,   'pip_value_per_lot': 6.4,  'pip_value_quote': 1000.0,
                 'min_lot': 0.01, 'unit': 'Lot'},
    # Crypto (to'g'ridan-to'g'ri): pip_value_per_lot = pip_size, ya'ni 1 birlik = 1 coin
    'BTC/USDT': {'pip_size': 1.0, 'pip_value_per_lot': 1.0, 'min_lot': 0.001, 'unit': 'BTC', 'is_crypto': True},
    'ETH/USDT': {'pip_size': 1.0, 'pip_value_per_lot': 1.0, 'min_lot': 0.01,  'unit': 'ETH', 'is_crypto': True},
    'XRP/USDT': {'pip_size': 0.0001, 'pip_value_per_lot': 0.0001, 'min_lot': 1.0, 'unit': 'XRP', 'is_crypto': True},
    'SOL/USDT': {'pip_size': 0.01, 'pip_value_per_lot': 0.01, 'min_lot': 0.1, 'unit': 'SOL', 'is_crypto': True},
    'AVAX/USD': {'pip_size': 0.01, 'pip_value_per_lot': 0.01, 'min_lot': 0.1, 'unit': 'AVAX', 'is_crypto': True},
}

def pip_value_per_lot(spec: dict, entry: float) -> float:
    """1 lot uchun 1 pip qiymati ($).

    `pip_value_quote` bor bo'lsa (USD asosli juftlik, masalan USD/JPY), qiymat kotirovka
    valyutasida berilgan va kurs (entry) bo'yicha dollarga o'tkaziladi. Aks holda
    jadvaldagi qat'iy `pip_value_per_lot` olinadi.
    """
    quote = spec.get('pip_value_quote')
    if quote and entry > 0:
        return quote / entry
    return spec['pip_value_per_lot']


def calculate_position(balance: float, risk_pct: float,
                       entry: float, sl: float, symbol: str) -> dict:
    """
    Kapital va SL asosida optimal pozitsiya hajmini hisoblash.

    Returns:
        dict: {
            'risk_dollar': float,   # Xavf ostidagi dollar miqdori
            'sl_pips': float,       # SL masofasi (pip/birlik)
            'lot_size': float,      # Tavsiya etilgan lot hajmi
            'unit': str,            # Birlik nomi (Lot, BTC, ETH...)
            'rr': str,              # Risk:Reward nisbati (masalan "1:2")
        }
    """
    spec = INSTRUMENT_SPECS.get(symbol.upper(), INSTRUMENT_SPECS.get('EUR/USD'))

    risk_dollar   = round(balance * risk_pct / 100, 2)
    sl_distance   = abs(entry - sl)

    if sl_distance == 0 or entry == 0:
        return {'risk_dollar': risk_dollar, 'sl_pips': 0, 'lot_size': 0.0, 'unit': spec['unit'],
                'below_min': False}

    # Pip soni
    sl_pips = sl_distance / spec['pip_size']

    # Lot = Xavf $ / (Pip soni × Bir Lot Pip Qiymati)
    risk_per_lot = sl_pips * pip_value_per_lot(spec, entry)
    lot_size = floor_to_step(risk_dollar / risk_per_lot, spec.get('step', spec['min_lot']))

    # Minimal lotga yetmasa, uni "ko'tarib" riskni oshirmaymiz: lot 0 va ogohlantirish
    below_min = lot_size < spec['min_lot']
    if below_min:
        lot_size = 0.0

    return {
        'risk_dollar': risk_dollar,
        'sl_pips':     round(sl_pips, 1),
        'sl_delta':    round(sl_distance, 4),
        'sl_perc':     round((sl_distance / entry) * 100, 2),
        'lot_size':    lot_size,
        'unit':        spec['unit'],
        'is_crypto':   spec.get('is_crypto', False),
        'below_min':   below_min,
        'min_lot':     spec['min_lot'],
        'risk_at_min': spec['min_lot'] * risk_per_lot,
    }


def format_position_line(balance: float, risk_pct: float,
                         entry: float, sl: float, tp1: float,
                         tp2: float, symbol: str) -> str:
    """Signal xabariga qo'shish uchun tayyor qator."""
    d = calculate_position(balance, risk_pct, entry, sl, symbol)
    if d['lot_size'] == 0 and not d['below_min']:
        return f"💰 Risk: ${d['risk_dollar']:.0f} ({risk_pct}%)"

    rr1 = abs(tp1 - entry) / abs(sl - entry) if abs(sl - entry) else 0
    rr2 = abs(tp2 - entry) / abs(sl - entry) if abs(sl - entry) else 0

    # Kripto uchun pips o'rniga delta va foizni ko'rsatamiz
    if d['is_crypto']:
        sl_info = f"<code>${d['sl_delta']} ({d['sl_perc']}%)</code>"
    else:
        sl_info = f"<code>{d['sl_pips']:.0f} pip</code>"

    if d['below_min']:
        size_info = (
            f"⚠️ minimal {d['min_lot']:g} {d['unit']} ham riskka sig'maydi "
            f"(xavf ≈ ${d['risk_at_min']:.2f})"
        )
    else:
        size_info = f"<code>{d['lot_size']} {d['unit']}</code>"

    return (
        f"💰 <b>Position Sizing:</b>\n"
        f"   ├ Risk: <code>${d['risk_dollar']:.0f} ({risk_pct}%)</code>\n"
        f"   ├ SL masofa: {sl_info}\n"
        f"   ├ Hajm: {size_info}\n"
        f"   └ R:R → TP1: <code>1:{rr1:.1f}</code> | TP2: <code>1:{rr2:.1f}</code>"
    )
