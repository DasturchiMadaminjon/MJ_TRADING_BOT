import io
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import matplotlib.pyplot as plt
try:
    import mplfinance as mpf
except ImportError:
    mpf = None
import numpy as np
import pandas as pd

from utils.psychology_guard import check_trading_psychology
from utils.smc_fibo_patterns import (
    calc_fibo_engulfing_levels,
    detect_engulfing,
    detect_order_blocks,
)
from utils.smc_sessions import detect_asian_sweep, get_session_info


@dataclass
class Signal:
    direction: str
    symbol: str
    entry: float
    sl: float
    tp1: float
    tp2: float
    tp3: float
    quality: float
    reason: str
    timestamp: pd.Timestamp


class GeminiIndicator:
    """
    SMC (Smart Money Concepts) Quant-Grade Signal Generator.
    Marcos Leitao SMC darsligi + Fibo & Engulfing + Psixologiya himoyasi asosida.
    """

    def __init__(self, config: dict):
        self.cfg = config
        self.smc = config.get('smc', {})
        self.tp = config.get('tp', {})
        self.min_rr = 1.5

    # ------------------------------------------------------------------
    # 1. SWING POINT ENGINE (Fractal Logic)
    # ------------------------------------------------------------------

    def _get_swings(self, df: pd.DataFrame, n: int = 5) -> Tuple[pd.Series, pd.Series]:
        pivot_h = df['high'].shift(n) == df['high'].rolling(window=2 * n + 1).max()
        pivot_l = df['low'].shift(n) == df['low'].rolling(window=2 * n + 1).min()
        return pivot_h, pivot_l

    # ------------------------------------------------------------------
    # 2. MTF TREND GUARD
    # ------------------------------------------------------------------

    def _get_trend(self, df: pd.DataFrame) -> str:
        if len(df) < 200:
            return 'neutral'
        ema200 = df['close'].ewm(span=200, adjust=False).mean().iloc[-1]
        last_close = df['close'].iloc[-1]
        if last_close > ema200:
            return 'bullish'
        if last_close < ema200:
            return 'bearish'
        return 'neutral'

    # ------------------------------------------------------------------
    # 3. CORE LOGIC: SWEEP VS BOS VS CHoCH
    # ------------------------------------------------------------------

    def _detect_structure_break(self, df: pd.DataFrame, n: int = 5) -> Dict:
        """BOS (trend davomi), Sweep (likvidlik olish) va CHoCH (burilish) aniqlash."""
        ph, pl = self._get_swings(df, n)
        valid_ph_prices = df['high'].shift(n)[ph]
        valid_pl_prices = df['low'].shift(n)[pl]

        last_ph = valid_ph_prices.iloc[-1] if not valid_ph_prices.empty else None
        last_pl = valid_pl_prices.iloc[-1] if not valid_pl_prices.empty else None
        prev_ph = valid_ph_prices.iloc[-2] if len(valid_ph_prices) >= 2 else None
        prev_pl = valid_pl_prices.iloc[-2] if len(valid_pl_prices) >= 2 else None

        curr = df.iloc[-1]
        res = {
            'bos_up': False,
            'bos_down': False,
            'sweep_up': False,
            'sweep_down': False,
            'choch_up': False,
            'choch_down': False,
        }

        # Bullish Break / Sweep / CHoCH
        if last_ph is not None and pd.notna(last_ph) and curr['high'] > last_ph:
            if curr['close'] > last_ph:
                res['bos_up'] = True
                if prev_ph is not None and pd.notna(prev_ph) and last_ph < prev_ph:
                    res['choch_up'] = True
            else:
                res['sweep_up'] = True

        # Bearish Break / Sweep / CHoCH
        if last_pl is not None and pd.notna(last_pl) and curr['low'] < last_pl:
            if curr['close'] < last_pl:
                res['bos_down'] = True
                if prev_pl is not None and pd.notna(prev_pl) and last_pl > prev_pl:
                    res['choch_down'] = True
            else:
                res['sweep_down'] = True

        return res

    # ------------------------------------------------------------------
    # 4. FIBONACCI & ZONES (Premium/Discount)
    # ------------------------------------------------------------------

    def _get_fibo_zone(self, low: float, high: float, price: float) -> str:
        rng = high - low
        if rng <= 0:
            return 'neutral'
        retracement = (high - price) / rng
        if retracement >= 0.618:
            return 'discount'
        if retracement <= 0.382:
            return 'premium'
        return 'equilibrium'

    def _find_unmitigated_fvg(self, df: pd.DataFrame) -> Dict[str, Optional[Tuple[float, float]]]:
        res = {'bullish': None, 'bearish': None}
        for i in range(len(df) - 1, 2, -1):
            if res['bullish'] is None and df['high'].iat[i - 2] < df['low'].iat[i]:
                gap = (df['high'].iat[i - 2], df['low'].iat[i])
                future_lows = df['low'].iloc[i + 1:]
                if len(future_lows) == 0 or future_lows.min() > gap[1]:
                    res['bullish'] = gap
            if res['bearish'] is None and df['low'].iat[i - 2] > df['high'].iat[i]:
                gap = (df['high'].iat[i], df['low'].iat[i - 2])
                future_highs = df['high'].iloc[i + 1:]
                if len(future_highs) == 0 or future_highs.max() < gap[0]:
                    res['bearish'] = gap
            if res['bullish'] and res['bearish']:
                break
        return res

    # ------------------------------------------------------------------
    # 5. ATR DYNAMIC STOP-LOSS
    # ------------------------------------------------------------------

    def _get_atr_buffer(self, df: pd.DataFrame) -> float:
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        true_range = np.max(ranges, axis=1)
        return true_range.rolling(14).mean().iloc[-1]

    # ------------------------------------------------------------------
    # 6. VISUALIZATION ENGINE (For AI & Telegram)
    # ------------------------------------------------------------------

    def draw_chart_bytes(self, df: pd.DataFrame, symbol: str, signal: Optional[Signal] = None) -> bytes:
        if mpf is None:
            return b""
        try:
            plot_df = df.tail(50).copy()
            mc = mpf.make_marketcolors(up='green', down='red', inherit=True)
            s = mpf.make_mpf_style(marketcolors=mc, gridstyle='dotted')

            hlines_prices = []
            hlines_colors = []
            if signal:
                hlines_prices = [float(signal.entry), float(signal.sl), float(signal.tp1)]
                hlines_colors = ['blue', 'red', 'green']

            buf = io.BytesIO()
            fig, _ = mpf.plot(
                plot_df,
                type='candle',
                style=s,
                title=f"\n{symbol} ({plot_df.index[-1].strftime('%H:%M')})",
                ylabel='Price',
                hlines=dict(hlines=hlines_prices, colors=hlines_colors, linestyle='dashed'),
                returnfig=True,
                figsize=(10, 6),
            )
            fig.savefig(buf, format='png', bbox_inches='tight')
            plt.close(fig)
            buf.seek(0)
            return buf.read()
        except Exception as e:
            print(f"DEBUG: draw_chart_bytes error: {e}")
            return b""

    def generate_signal(
        self,
        df: pd.DataFrame,
        symbol: str,
        tf: str = '15m',
        loss_streak: int = 0,
        htf_df: Optional[pd.DataFrame] = None,
    ) -> Optional[Signal]:
        if len(df) < 50:
            return None

        # Psixologik himoya: ketma-ket 2+ zararda yangi signalni to'xtatish (Ch 12 & 13)
        max_losses = int(self.smc.get('max_consecutive_losses', 2))
        psych_ok, _ = check_trading_psychology(
            loss_streak=loss_streak,
            max_consecutive_losses=max_losses,
        )
        if not psych_ok:
            return None

        htf_trend = self._get_trend(htf_df) if htf_df is not None else 'neutral'
        struct = self._detect_structure_break(df)
        atr = self._get_atr_buffer(df)
        curr_price = float(df['close'].iloc[-1])

        recent_high = float(df['high'].rolling(100).max().iloc[-1])
        recent_low = float(df['low'].rolling(100).min().iloc[-1])
        zone = self._get_fibo_zone(recent_low, recent_high, curr_price)
        fvgs = self._find_unmitigated_fvg(df.tail(100))
        engulf = detect_engulfing(df)
        obs = detect_order_blocks(df)
        asian_sweep = detect_asian_sweep(df)
        sess = get_session_info()

        target_min_q = float(self.smc.get('min_quality', 70.0))

        def calculate_quality(
            direction: str,
            current_zone: str,
            trend: str,
            has_fvg: bool,
            has_ob: bool,
            has_engulf: bool,
            has_choch: bool,
            has_sweep: bool,
            risk_reward: float,
        ) -> float:
            score = 30.0
            if (direction == 'buy' and current_zone == 'discount') or (
                direction == 'sell' and current_zone == 'premium'
            ):
                score += 20.0
            if (direction == 'buy' and trend != 'bearish') or (
                direction == 'sell' and trend != 'bullish'
            ):
                score += 15.0
            if has_fvg:
                score += 15.0
            if has_ob:
                score += 5.0
            if has_engulf:
                score += 5.0
            if has_choch:
                score += 5.0
            if has_sweep:
                score += 5.0
            score += float(sess.get('quality_bonus', 0.0))
            if risk_reward >= 2.5:
                score += 10.0
            elif risk_reward >= 1.5:
                score += 5.0
            return max(0.0, min(score, 100.0))

        # --- BUY SIGNAL LOGIC ---
        if struct['bos_up'] or struct['choch_up'] or (target_min_q <= 50 and struct['sweep_up']):
            sl = recent_low - (atr * 0.5)
            risk = curr_price - sl
            if risk > 0:
                rr = (recent_high - curr_price) / risk
                q = calculate_quality(
                    'buy',
                    zone,
                    htf_trend,
                    fvgs['bullish'] is not None,
                    obs['bullish'] is not None,
                    engulf['bullish_engulfing'],
                    struct['choch_up'],
                    asian_sweep['swept_asian_low'] or struct['sweep_up'],
                    rr,
                )
                if q >= target_min_q:
                    fibo_lvls = calc_fibo_engulfing_levels('buy', recent_low, recent_high)
                    tp1 = fibo_lvls.get('tp1_1272', curr_price + risk * 1.5)
                    tp2 = fibo_lvls.get('tp2_1618', curr_price + risk * 2.5)
                    if tp1 <= curr_price:
                        tp1 = curr_price + risk * 1.5
                    if tp2 <= tp1:
                        tp2 = curr_price + risk * 2.5
                    return Signal(
                        direction='buy',
                        symbol=symbol,
                        entry=curr_price,
                        sl=sl,
                        tp1=tp1,
                        tp2=tp2,
                        tp3=curr_price + risk * 4.0,
                        quality=q,
                        reason=f"SMC+Fibo ({sess['session']}, Q:{q}%)",
                        timestamp=pd.Timestamp.now(),
                    )

        # --- SELL SIGNAL LOGIC ---
        if struct['bos_down'] or struct['choch_down'] or (target_min_q <= 50 and struct['sweep_down']):
            sl = recent_high + (atr * 0.5)
            risk = sl - curr_price
            if risk > 0:
                rr = (curr_price - recent_low) / risk
                q = calculate_quality(
                    'sell',
                    zone,
                    htf_trend,
                    fvgs['bearish'] is not None,
                    obs['bearish'] is not None,
                    engulf['bearish_engulfing'],
                    struct['choch_down'],
                    asian_sweep['swept_asian_high'] or struct['sweep_down'],
                    rr,
                )
                if q >= target_min_q:
                    fibo_lvls = calc_fibo_engulfing_levels('sell', recent_low, recent_high)
                    tp1 = fibo_lvls.get('tp1_1272', curr_price - risk * 1.5)
                    tp2 = fibo_lvls.get('tp2_1618', curr_price - risk * 2.5)
                    if tp1 >= curr_price:
                        tp1 = curr_price - risk * 1.5
                    if tp2 >= tp1:
                        tp2 = curr_price - risk * 2.5
                    return Signal(
                        direction='sell',
                        symbol=symbol,
                        entry=curr_price,
                        sl=sl,
                        tp1=tp1,
                        tp2=tp2,
                        tp3=curr_price - risk * 4.0,
                        quality=q,
                        reason=f"SMC+Fibo ({sess['session']}, Q:{q}%)",
                        timestamp=pd.Timestamp.now(),
                    )

        return None
