import pandas as pd
import numpy as np
import io
import matplotlib.pyplot as plt
try:  # mplfinance ixtiyoriy: yo'q bo'lsa grafik bo'sh bytes bo'lib, signal tahlili davom etadi
    import mplfinance as mpf
except ImportError:  # pragma: no cover - muhitga bog'liq
    mpf = None
from dataclasses import dataclass
from typing import Optional, List, Dict, Tuple

from core import smc_tools
from utils import smc_fibo_patterns, smc_sessions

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
    Professional Hedge Fund mantiqi: MTF Sync, FVG/OB Pullback, Sweep Protection.
    """

    def __init__(self, config: dict):
        self.cfg = config
        self.smc = config.get('smc') or {}
        self.tp  = config.get('tp') or {}
        self.min_rr = self._float(self.smc.get('min_rr'), 1.5, minimum=0.0)  # Realist: 1.5
        self.swing_len = int(self._float(self.smc.get('swing_len'), 5, minimum=2))

    @staticmethod
    def _float(raw, default: float, minimum: Optional[float] = None) -> float:
        """Sozlamani songa aylantiradi; noto'g'ri yoki minimumdan past bo'lsa default."""
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return float(default)
        if value != value or (minimum is not None and value < minimum):
            return float(default)
        return value

    def _mults(self, counter_trend: bool = False) -> Tuple[float, float, float]:
        """TP1/TP2/TP3 ning risk ko'paytmalari (settings: tp.tp1_mult/tp2_mult/tp3_mult).

        Trendga qarshi (CHoCH dan keyingi) savdoda maqsadlar qisqa: kitob "qisqa maqsad" deydi.
        """
        if counter_trend:
            raw = self.smc.get('counter_trend_tp') or (1.0, 1.5, 2.0)
            try:
                a, b, c = (float(x) for x in raw)
                if 0 < a <= b <= c:
                    return a, b, c
            except (TypeError, ValueError):
                pass
            return 1.0, 1.5, 2.0
        return (
            self._float(self.tp.get('tp1_mult'), 1.5, minimum=0.01),
            self._float(self.tp.get('tp2_mult'), 2.5, minimum=0.01),
            self._float(self.tp.get('tp3_mult'), 4.0, minimum=0.01),
        )

    def _mode_text(self) -> str:
        return str(self.smc.get('signal_mode') or '').lower()

    def _sweeps_enabled(self, min_quality: float) -> bool:
        """Sweep (likvidlik olish) signali: past sifat chegarasida yoki aniq yoqilganda."""
        return min_quality <= 50 or 'sweep' in self._mode_text() or bool(self.smc.get('sweep_enabled'))

    def _pullback_enabled(self) -> bool:
        return 'pullback' in self._mode_text() or bool(self.smc.get('pullback_enabled'))

    def _fibo_engulfing_enabled(self) -> bool:
        mode = self._mode_text()
        return 'engulf' in mode or bool(self.smc.get('fibo_engulfing_enabled'))

    # ------------------------------------------------------------------
    # D3 (v27.5 dan): Fibo 1.272/1.618 maqsadlari, Osiyo sweep, sessiya bonusi.
    # Uchalasi ham sukut bo'yicha O'CHIQ: yoqilmaguncha signal o'zgarmaydi.
    # ------------------------------------------------------------------
    def _targets(self, direction: str, price: float, risk: float,
                 mults: Tuple[float, float, float], low: float, high: float,
                 counter: bool = False) -> Tuple[float, float, float]:
        """TP1/TP2/TP3 narxlari. `smc.tp_mode`: 'rr' (sukut) | 'fibo'.

        'fibo': TP1 = 1.272, TP2 = 1.618 kengayish (swing low..high diapazoni). Faqat
        1.0*risk <= TP1 < TP2 <= `smc.fibo_tp_max_rr` (6.0) * risk bo'lganda; aks holda
        (yoki trendga qarshi savdoda, yoki diapazon noto'g'ri bo'lsa) risk ko'paytmalari
        ishlatiladi. TP3 = max(RR TP3, TP2 + (TP2 - TP1)).
        """
        sign = 1.0 if direction == 'buy' else -1.0
        m1, m2, m3 = mults
        plain = (price + sign * risk * m1, price + sign * risk * m2,
                 price + sign * risk * m3)
        if counter or str(self.smc.get('tp_mode') or 'rr').lower() != 'fibo':
            return plain
        levels = smc_fibo_patterns.calc_fibo_engulfing_levels(direction, low, high)
        if not levels or not risk > 0:
            return plain
        d1 = sign * (levels['tp1_1272'] - price)
        d2 = sign * (levels['tp2_1618'] - price)
        max_rr = self._float(self.smc.get('fibo_tp_max_rr'), 6.0, minimum=1.0)
        if not (risk <= d1 < d2 <= max_rr * risk):
            return plain
        d3 = max(m3 * risk, d2 + (d2 - d1))
        return price + sign * d1, price + sign * d2, price + sign * d3

    def _asian_flags(self, df: pd.DataFrame) -> Tuple[bool, bool]:
        """(Osiyo high olindi, Osiyo low olindi). `smc.asian_sweep` o'chiq bo'lsa (False, False)."""
        if not self.smc.get('asian_sweep'):
            return False, False
        try:
            res = smc_sessions.detect_asian_range_sweep(df)
            return bool(res.get('swept_asian_high')), bool(res.get('swept_asian_low'))
        except Exception:
            return False, False

    def _session_bonus(self, df: pd.DataFrame) -> float:
        """Oxirgi sham vaqtidagi sessiya bonusi (London/NY +10, NY Lunch -5).

        Faqat `smc.session_bonus: true` bo'lganda; indeks vaqt turida bo'lmasa joriy UTC vaqt.
        """
        if not self.smc.get('session_bonus'):
            return 0.0
        stamp = None
        try:
            if isinstance(df.index, pd.DatetimeIndex) and len(df.index):
                stamp = df.index[-1].to_pydatetime()
            return float(smc_sessions.get_session_info(stamp)['quality_bonus'])
        except Exception:
            return 0.0

    # ------------------------------------------------------------------
    # 1. SWING POINT ENGINE (Fractal Logic)
    # ------------------------------------------------------------------

    def _get_swings(self, df: pd.DataFrame, n: int = 5) -> Tuple[pd.Series, pd.Series]:
        """Pivot High va Low nuqtalarini aniqlash (live va backtest uchun bir xil).

        Shartnoma: ph[i] True  <=>  (i - n)-sham ikki tomonida n tadan shamdan
        baland (pl uchun past) va u i-shamda tasdiqlanadi. Oyna faqat i-shamda
        tugaydi (kelajak yo'q), shuning uchun yangi sham eski pivotni o'zgartirmaydi.
        Eski kod markazlashgan oynani siljitilgan qatorga qo'llab, tasdiqlashni
        n emas 2n shamga kechiktirardi.
        """
        return smc_tools.pivot_flags(df, n)

    # ------------------------------------------------------------------
    # 2. MTF TREND GUARD
    # ------------------------------------------------------------------

    def _get_trend(self, df: pd.DataFrame) -> str:
        """Katta taymfreym trendini aniqlash (EMA 200 + Market Structure)."""
        if len(df) < 200: return 'neutral'
        ema200 = df['close'].ewm(span=200, adjust=False).mean().iloc[-1]
        last_close = df['close'].iloc[-1]
        
        if last_close > ema200: return 'bullish'
        if last_close < ema200: return 'bearish'
        return 'neutral'

    # ------------------------------------------------------------------
    # 3. CORE LOGIC: SWEEP VS BOS
    # ------------------------------------------------------------------

    def _detect_structure_break(self, df: pd.DataFrame, n: Optional[int] = None) -> Dict:
        """
        BOS (Body Break) va Sweep (Wick Break) farqlash.
        Sweep: Narx soyasi bilan o'tib, tana bilan qaytsa.
        BOS: Narx tanasi (body) bilan yopilsa.

        `n` berilmasa `smc.swing_len` (sukut 5) olinadi.
        Kalitlar: sweep_up = yuqoridagi likvidlik olindi (SELL tomoni uchun),
        sweep_down = pastdagi likvidlik olindi (BUY tomoni uchun).
        """
        n = self.swing_len if n is None else n
        ph, pl = self._get_swings(df, n)
        # Hozirgi shamgacha (shu jumladan) tasdiqlangan pivotlar; eng yangisi daraja bo'ladi
        # ph[i] True degani -> i-n dagi sham pivot bo'lgan
        valid_ph_prices = df['high'].shift(n)[ph]
        valid_pl_prices = df['low'].shift(n)[pl]
        
        # Pivot topilmasa daraja yo'q: avval 0 olinib, har qanday sham "BOS" bo'lib qolardi
        last_ph = valid_ph_prices.iloc[-1] if not valid_ph_prices.empty else None
        last_pl = valid_pl_prices.iloc[-1] if not valid_pl_prices.empty else None
        
        curr = df.iloc[-1]
        
        res = {'bos_up': False, 'bos_down': False, 'sweep_up': False, 'sweep_down': False}
        
        # BOS faqat YANGI sinish: oldingi sham hali pivot ichida yopilgan bo'lishi kerak.
        # Aks holda eski pivotdan yuqorida turgan HAR BIR sham "BOS" bo'lib qolardi.
        fresh = bool(self.smc.get('bos_fresh_only', True))
        prev_close = float(df['close'].iloc[-2]) if len(df) > 1 else None

        # Bullish Break
        if last_ph is not None and pd.notna(last_ph) and curr['high'] > last_ph:
            if curr['close'] > last_ph:
                if not fresh or prev_close is None or prev_close <= last_ph:
                    res['bos_up'] = True
            else: res['sweep_up'] = True
            
        # Bearish Break
        if last_pl is not None and pd.notna(last_pl) and curr['low'] < last_pl:
            if curr['close'] < last_pl:
                if not fresh or prev_close is None or prev_close >= last_pl:
                    res['bos_down'] = True
            else: res['sweep_down'] = True
            
        return res

    # ------------------------------------------------------------------
    # 4. FIBONACCI & ZONES (Premium/Discount)
    # ------------------------------------------------------------------

    def _get_fibo_zone(self, low: float, high: float, price: float) -> str:
        """Narx Discount (BUY uchun) yoki Premium (SELL uchun) zonadami?"""
        rng = high - low
        if rng <= 0: return 'neutral'
        
        retracement = (high - price) / rng
        if retracement >= 0.618: return 'discount'  # 0.618 - 0.786 oralig'i
        if retracement <= 0.382: return 'premium'
        return 'equilibrium'

    def _find_unmitigated_fvg(self, df: pd.DataFrame) -> Dict[str, Optional[Tuple[float, float]]]:
        """Yopilmagan FVG (Fair Value Gap) topish (Bullish va Bearish alohida)."""
        res = {'bullish': None, 'bearish': None}
        for i in range(len(df)-1, 2, -1):
            # Bullish FVG
            if res['bullish'] is None and df['high'].iat[i-2] < df['low'].iat[i]:
                gap = (df['high'].iat[i-2], df['low'].iat[i])
                future_lows = df['low'].iloc[i+1:]
                if len(future_lows) == 0 or future_lows.min() > gap[1]: # Hali yopilmagan
                    res['bullish'] = gap
            # Bearish FVG
            if res['bearish'] is None and df['low'].iat[i-2] > df['high'].iat[i]:
                gap = (df['high'].iat[i], df['low'].iat[i-2])
                future_highs = df['high'].iloc[i+1:]
                if len(future_highs) == 0 or future_highs.max() < gap[0]: # Hali yopilmagan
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
        """
        OHLCV ma'lumotlarini rasmga (bytes) aylantirib beradi.
        SMC darajalari (BOS, FVG, Entry, SL, TP) rasmda belgilanadi.
        """
        if mpf is None:
            return b""
        try:
            # So'nggi 50 ta shamni olamiz
            plot_df = df.tail(50).copy()
            
            # Ranglar sxemasi
            mc = mpf.make_marketcolors(up='green', down='red', inherit=True)
            s  = mpf.make_mpf_style(marketcolors=mc, gridstyle='dotted')
            
            # Qo'shimcha chiziqlar (Entry, SL, TP)
            hlines_prices = []
            hlines_colors = []
            if signal:
                hlines_prices = [float(signal.entry), float(signal.sl), float(signal.tp1)]
                hlines_colors = ['blue', 'red', 'green']

            buf = io.BytesIO()
            
            # Grafik chizish
            fig, axes = mpf.plot(
                plot_df,
                type='candle',
                style=s,
                title=f"\n{symbol} ({plot_df.index[-1].strftime('%H:%M')})",
                ylabel='Price',
                hlines=dict(hlines=hlines_prices, colors=hlines_colors, linestyle='dashed'),
                returnfig=True,
                figsize=(10, 6)
            )
            
            # Rasmni saqlash
            fig.savefig(buf, format='png', bbox_inches='tight')
            plt.close(fig)
            buf.seek(0)
            return buf.read()
            
        except Exception as e:
            print(f"DEBUG: draw_chart_bytes error: {e}")
            return b""

    # ------------------------------------------------------------------
    # 7. POI (Order Block / FVG), HTF moslik, sifat bahosi
    # ------------------------------------------------------------------

    def _poi(self, df: pd.DataFrame, direction: str, atr: float) -> Dict:
        """Point of Interest: yopilmagan FVG va/yoki yangi (mitigatsiyalanmagan) Order Block.

        Kitob: Order Block kuchli displacement dan oldingi oxirgi qarama-qarshi sham;
        `smc.ob_strength` (sukut 1.5) = displacement tanasi kamida shuncha ATR bo'lishi kerak.
        """
        fvgs = self._find_unmitigated_fvg(df.tail(100))
        fvg = fvgs['bullish'] if direction == 'buy' else fvgs['bearish']
        strength = self._float(self.smc.get('ob_strength'), 1.5, minimum=0.1)
        ob = smc_tools.find_order_block(df, direction, atr, strength=strength)
        ob_fresh = ob is not None and not ob['mitigated']
        return {
            'fvg': fvg,
            'ob': ob,
            'has_poi': bool(fvg is not None or ob_fresh),
            'both': bool(fvg is not None and ob_fresh),
        }

    def _alignment(self, direction: str, htf_trend: str, choch: Dict) -> Tuple[bool, bool]:
        """(ruxsat, trendga_qarshi). Kitob: trend bilan savdo; qarshi trend faqat CHoCH dan keyin.

        `smc.htf_alignment`: 'block' (sukut) | 'score' | 'off'. score/off: eski xatti-harakat
        (qarshi trend faqat ballni pasaytiradi).
        """
        mode = str(self.smc.get('htf_alignment') or 'block').lower()
        opposite = (direction == 'buy' and htf_trend == 'bearish') or \
                   (direction == 'sell' and htf_trend == 'bullish')
        if not opposite or mode in ('score', 'off'):
            return True, False
        has_choch = bool(choch.get('choch_up')) if direction == 'buy' else bool(choch.get('choch_down'))
        if has_choch:
            return True, True
        return False, False

    @staticmethod
    def _quality(direction: str, zone: str, trend: str, poi: Dict, risk_reward: float) -> float:
        score = 30.0  # Boshlang'ich ball (Struktura mavjudligi uchun)

        # Zona mosligi (BUY: discount, SELL: premium)
        if (direction == 'buy' and zone == 'discount') or (direction == 'sell' and zone == 'premium'):
            score += 20.0

        # Trend mosligi
        if (direction == 'buy' and trend != 'bearish') or (direction == 'sell' and trend != 'bullish'):
            score += 20.0

        # POI: yopilmagan FVG yoki yangi Order Block (ikkalasi bo'lsa kichik bonus)
        if poi['has_poi']:
            score += 20.0
            if poi['both']:
                score += 5.0

        # R:R sifati
        if risk_reward >= 2.5: score += 10.0
        elif risk_reward >= 1.5: score += 5.0

        return min(score, 100.0)

    @staticmethod
    def _poi_tags(poi: Dict) -> List[str]:
        tags = []
        if poi['ob'] is not None and not poi['ob']['mitigated']:
            tags.append(f"OB {poi['ob']['low']:.5g}-{poi['ob']['high']:.5g}")
        if poi['fvg'] is not None:
            tags.append(f"FVG {poi['fvg'][0]:.5g}-{poi['fvg'][1]:.5g}")
        return tags

    def _quality_book(self, setup: Dict, htf_trend: str, poi: Dict) -> float:
        """Kitob setuplari (Pullback, Fibo+Engulfing) sifat bahosi, 0..100."""
        direction = setup['direction']
        pullback = setup['name'] == 'Pullback'
        score = 40.0 if pullback else 45.0
        aligned = (direction == 'buy' and htf_trend == 'bullish') or \
                  (direction == 'sell' and htf_trend == 'bearish')
        if aligned:
            score += 20.0
        elif htf_trend == 'neutral':
            score += 10.0
        if pullback:
            score += 15.0 if 0.618 <= setup['retrace'] <= 0.786 else 5.0
        if poi['has_poi']:
            score += 15.0 if pullback else 10.0
        names = ' '.join(setup.get('patterns') or [])
        if 'Engulfing' in names or 'Star' in names:
            score += 10.0
        elif names:
            score += 5.0
        rr = setup['rr']
        if rr >= 2.0: score += 10.0
        elif rr >= 1.5: score += 5.0
        return min(score, 100.0)

    def _book_setups(self, df: pd.DataFrame, atr: float):
        """Yoqilgan kitob strategiyalari bo'yicha setup lar (avval Pullback, keyin Fibo+Engulfing)."""
        smc = self.smc
        if self._pullback_enabled():
            zone = smc.get('pullback_zone')
            try:
                lo, hi = (float(x) for x in zone)
                if not (0 < lo < hi < 1):
                    raise ValueError
                zone = (lo, hi)
            except (TypeError, ValueError):
                zone = (0.5, 0.786)
            tp2_level = self._float(smc.get('fibo_target_tp2'), 1.618)
            if tp2_level <= 1.272:
                tp2_level = 1.618
            yield smc_tools.pullback_setup(
                df, atr, n=self.swing_len,
                max_age=int(self._float(smc.get('pullback_max_age'), 20, minimum=1)),
                zone=zone, min_rr=self.min_rr,
                require_pattern=bool(smc.get('pullback_require_pattern', True)),
                sl_buffer_atr=self._float(smc.get('sl_buffer_atr'), 0.1, minimum=0.0),
                ob_strength=self._float(smc.get('ob_strength'), 1.5, minimum=0.1),
                targets=(1.272, max(tp2_level, 1.273), max(2.0, tp2_level + 0.1)),
            )
        if self._fibo_engulfing_enabled():
            yield smc_tools.fibo_engulfing_setup(
                df, atr,
                max_age=int(self._float(smc.get('engulf_max_age'), 10, minimum=1)),
                min_rr=self.min_rr,
                sl_buffer_atr=self._float(smc.get('sl_buffer_atr'), 0.1, minimum=0.0),
                full=bool(smc.get('engulf_full', True)),
            )

    def _signal_from_setup(self, setup: Dict, symbol: str, htf_trend: str, choch: Dict,
                           df: pd.DataFrame, atr: float, min_quality: float) -> Optional[Signal]:
        allowed, counter = self._alignment(setup['direction'], htf_trend, choch)
        if not allowed or counter:  # bu strategiyalar trendga qarshi savdo qilmaydi
            return None
        poi = self._poi(df, setup['direction'], atr)
        q = self._quality_book(setup, htf_trend, poi)
        if q < min_quality:
            return None
        if setup['name'] == 'Pullback':
            detail = f"retr {setup['retrace']:.2f}"
        else:
            detail = f"fibo {setup['level']:.2f}"
        parts = [f"{'SMC Pullback' if setup['name'] == 'Pullback' else 'Fibo+Engulfing'} (Q:{q}%)", detail]
        parts.append(', '.join(setup['patterns']) if setup['patterns'] else "tasdiq shamsiz")
        parts += self._poi_tags(poi)
        return Signal(
            direction=setup['direction'], symbol=symbol, entry=setup['entry'],
            sl=setup['sl'], tp1=setup['tp1'], tp2=setup['tp2'], tp3=setup['tp3'],
            quality=q, reason=' | '.join(parts), timestamp=pd.Timestamp.now(),
        )

    def generate_signal(self, df: pd.DataFrame, symbol: str, tf: str = '15m', loss_streak: int = 0, htf_df: Optional[pd.DataFrame] = None) -> Optional[Signal]:
        if len(df) < 50: return None

        # 1. MTF Trend Check
        htf_trend = self._get_trend(htf_df) if htf_df is not None else 'neutral'

        # 2. Market Structure (BOS / Sweep) va CHoCH
        n = self.swing_len
        struct = self._detect_structure_break(df, n)
        choch = smc_tools.choch_flags(df, n)

        # 3. ATR Buffer for SL
        atr = self._get_atr_buffer(df)
        curr_price = df['close'].iloc[-1]

        # 4. Swing High/Low for Fibo & SL
        recent_high = df['high'].rolling(100).max().iloc[-1]
        recent_low = df['low'].rolling(100).min().iloc[-1]
        zone = self._get_fibo_zone(recent_low, recent_high, curr_price)

        # settings.yaml dan min_quality ni olamiz
        target_min_q = self._float(self.smc.get('min_quality'), 70.0)
        sweeps = self._sweeps_enabled(target_min_q)

        # --- BOS / SWEEP ---
        # Sweep: yuqoridagi likvidlik olindi -> SELL, pastdagi olindi -> BUY (kitob: sweepdan keyin
        # QARAMA-QARSHI tomonga qaytish).
        asian_high, asian_low = self._asian_flags(df)  # sukut: (False, False)
        session_bonus = self._session_bonus(df)        # sukut: 0.0
        triggers = (
            ('buy', struct['bos_up'], sweeps and struct['sweep_down'], asian_low),
            ('sell', struct['bos_down'], sweeps and struct['sweep_up'], asian_high),
        )
        for direction, bos, sweep, asian in triggers:
            if not (bos or sweep or asian):
                continue
            allowed, counter = self._alignment(direction, htf_trend, choch)
            if not allowed:
                continue
            if direction == 'buy':
                sl = recent_low - (atr * 0.5)
                risk = curr_price - sl
                rr = (recent_high - curr_price) / risk if risk > 0 else 0.0
            else:
                sl = recent_high + (atr * 0.5)
                risk = sl - curr_price
                rr = (curr_price - recent_low) / risk if risk > 0 else 0.0
            if not risk > 0:
                continue
            poi = self._poi(df, direction, atr)
            q = self._quality(direction, zone, htf_trend, poi, rr)
            if session_bonus:
                q = max(0.0, min(100.0, q + session_bonus))
            if q < target_min_q:
                continue
            tp1, tp2, tp3 = self._targets(
                direction, curr_price, risk, self._mults(counter), recent_low, recent_high, counter)
            tags = []
            if sweep and not bos:
                tags.append('Sweep (likvidlik olindi)')
            if asian:
                tags.append('Osiyo sweep (Judas Swing)')
            if session_bonus:
                tags.append(f'Sessiya {session_bonus:+g}')
            if counter:
                tags.append('CHoCH (trendga qarshi, qisqa maqsad)')
            tags += self._poi_tags(poi)
            reason = f"SMC Setup (Q:{q}%)" + ''.join(f" | {t}" for t in tags)
            return Signal(
                direction=direction, symbol=symbol, entry=curr_price,
                sl=sl, tp1=tp1, tp2=tp2, tp3=tp3,
                quality=q, reason=reason, timestamp=pd.Timestamp.now(),
            )

        # --- Kitob strategiyalari (sukut: o'chiq; smc.signal_mode orqali yoqiladi) ---
        if self._pullback_enabled() or self._fibo_engulfing_enabled():
            for setup in self._book_setups(df, atr):
                if setup is None:
                    continue
                sig = self._signal_from_setup(setup, symbol, htf_trend, choch, df, atr, target_min_q)
                if sig is not None:
                    return sig

        return None
