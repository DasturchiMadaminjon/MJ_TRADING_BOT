"""
ExchangeClient — yfinance Backend (AWS EC2 Uchun Optimallashtirilgan)
======================================================================
SABAB: Binance API AWS EC2 IP larini bloklaydi (400 Bad Request).
YECHIM: yfinance — Gold, Forex, Crypto — barchasi bepul va to'siqsiz.

Symbol xaritasi (settings.yaml → Yahoo Finance ticker):
  XAU/USD   → GC=F         (Gold Futures)
  EUR/USD   → EURUSD=X
  GBP/USD   → GBPUSD=X
  BTC/USDT  → BTC-USD
  ETH/USDT  → ETH-USD
  XRP/USDT  → XRP-USD
  USD/JPY   → USDJPY=X
  USD/CAD   → USDCAD=X
  USD/CHF   → USDCHF=X
  AUD/USD   → AUDUSD=X
  NZD/USD   → NZDUSD=X
  SOL/USDT  → SOL-USD
  AVAX/USD  → AVAX-USD
"""

import asyncio
import logging
import time
import pandas as pd
import yfinance as yf
from typing import Optional

logger = logging.getLogger(__name__)


# ── Symbol xaritasi ────────────────────────────────────────────────────────
SYMBOL_MAP = {
    # Metals
    "XAU/USD": "GC=F",
    "GOLD": "GC=F",
    "XAG/USD": "SI=F",
    "OIL/USD": "CL=F",

    # Forex
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "USD/CAD": "USDCAD=X",
    "USD/CHF": "USDCHF=X",
    "AUD/USD": "AUDUSD=X",
    "NZD/USD": "NZDUSD=X",
    "USD/TRY": "USDTRY=X",

    # Crypto
    "BTC/USDT": "BTC-USD",
    "ETH/USDT": "ETH-USD",
    "XRP/USDT": "XRP-USD",
    "SOL/USDT": "SOL-USD",
    "AVAX/USD": "AVAX-USD",
    "BNB/USDT": "BNB-USD",
    "ADA/USDT": "ADA-USD",
    "DOT/USDT": "DOT-USD",
}

# ── Timeframe xaritasi ─────────────────────────────────────────────────────
TF_MAP = {
    "1m":  "1m",
    "5m":  "5m",
    "15m": "15m",
    "30m": "30m",
    "1h":  "1h",
    "4h":  "1h",    # yfinance 4h yo'q → 1h olib resample qilamiz
    "1d":  "1d",
}

# Har bir timeframe uchun qancha kun tarix olish kerak (limit ni qoplash uchun)
PERIOD_DAYS = {
    "1m":  "7d",
    "5m":  "60d",
    "15m": "60d",
    "30m": "60d",
    "1h":  "730d",
    "4h":  "730d",
    "1d":  "max",
}


def _to_yahoo(symbol: str) -> str:
    """Bot symbolini Yahoo Finance ticker ga o'girish (XAU/USD -> GC=F)."""
    s = symbol.upper().strip()
    
    # Maxsus holatlar (Agar mappingda bo'lsa)
    if s in SYMBOL_MAP:
        ticker = SYMBOL_MAP[s]
    else:
        # Standart Forex/Crypto o'girish
        ticker = s.replace("/", "") + "=X"
        if "-" not in ticker and len(s) > 7: # Crypto bo'lishi mumkin
             ticker = s.replace("/", "-")
             
    logger.debug(f"[SYMBOL-MAP] {symbol} -> {ticker}")
    return ticker


def _fetch_sync(ticker: str, interval: str, period: str, limit: int) -> Optional[pd.DataFrame]:
    """Sinxron yfinance chaqiruvi (3 marta qayta urinish bilan)."""
    import time as _time
    for attempt in range(3):
        try:
            tk = yf.Ticker(ticker)
            df = tk.history(period=period, interval=interval, auto_adjust=True)

            if df is not None and not df.empty:
                # Ustun nomlarini kichik harfga o'girish
                df.columns = [c.lower() for c in df.columns]
                
                # Kerakli ustunlarni tanlash
                needed = ['open', 'high', 'low', 'close', 'volume']
                if all(c in df.columns for c in needed):
                    df = df[needed].copy()
                    
                    # Index ni UTC ga o'girish
                    if df.index.tzinfo is None:
                        df.index = df.index.tz_localize('UTC')
                    else:
                        df.index = df.index.tz_convert('UTC')
                    
                    df.dropna(inplace=True)
                    if len(df) > limit:
                        df = df.tail(limit)
                    
                    if not df.empty:
                        return df.astype(float)

            # Agar bo'sh bo'lsa yoki xato bo'lsa, biroz kutib qayta urinish
            _time.sleep(0.5 * (attempt + 1))
        except Exception as e:
            logger.debug(f"yfinance urinish {attempt+1} xato ({ticker}): {e}")
            _time.sleep(0.5 * (attempt + 1))
            
    logger.warning(f"yfinance: {ticker} uchun 3 ta urinishdan keyin ham ma'lumot olib bo'lmadi.")
    return None


# Bitta shamning davomiyligi (daqiqa): yopilmagan shamni aniqlash uchun
TF_MINUTES = {
    "1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440,
}


def drop_unclosed(df: Optional[pd.DataFrame], timeframe: str, now) -> Optional[pd.DataFrame]:
    """Hali yopilmagan (shakllanayotgan) oxirgi shamni olib tashlaydi.

    yfinance joriy shamni ham qaytaradi: uning close qiymati har soniyada o'zgaradi,
    shuning uchun signal 'entry' va BOS sharti tsiklma-tsikl o'zgarib turardi.
    Taymfreym noma'lum bo'lsa yoki ma'lumot bo'sh bo'lsa, df o'zgarmaydi.
    """
    minutes = TF_MINUTES.get(timeframe)
    if df is None or df.empty or minutes is None:
        return df
    last_open = pd.Timestamp(df.index[-1])
    if last_open.tzinfo is None:
        last_open = last_open.tz_localize("UTC")
    now = pd.Timestamp(now)
    if now.tzinfo is None:
        now = now.tz_localize("UTC")
    if last_open + pd.Timedelta(minutes=minutes) > now:
        return df.iloc[:-1]
    return df


def _resample_4h(df: pd.DataFrame) -> pd.DataFrame:
    """1h ma'lumotlarini 4h ga resample qilish."""
    df_4h = df.resample('4h').agg({
        'open':   'first',
        'high':   'max',
        'low':    'min',
        'close':  'last',
        'volume': 'sum',
    }).dropna()
    return df_4h


class ExchangeClient:
    """
    yfinance asosida bozor ma'lumotlarini oluvchi klass.
    AWS EC2 da Binance o'rniga ishonchli ishlaydi.
    """

    DEFAULT_CACHE_TTL_SEC = 60
    CACHE_MAX_ENTRIES = 256

    def __init__(self, config: dict):
        self.config = config
        ex_cfg = (config or {}).get("exchange") or {}
        try:
            self.cache_ttl_sec = float(ex_cfg.get("cache_ttl_sec", self.DEFAULT_CACHE_TTL_SEC))
        except (TypeError, ValueError):
            self.cache_ttl_sec = float(self.DEFAULT_CACHE_TTL_SEC)
        self._clock = time.monotonic
        self._utcnow = lambda: pd.Timestamp.now(tz="UTC")
        self._cache = {}      # kalit -> (vaqt, DataFrame)
        self._inflight = {}   # kalit -> asyncio.Task (bir xil so'rov bir marta yuklanadi)
        logger.info("ExchangeClient (yfinance) yuklandi. AWS EC2 uchun optimallashtirilgan.")
        print("INFO: ExchangeClient yfinance backend (Binance emas) OK")

    async def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 300,
        closed_only: bool = False,
    ) -> Optional[pd.DataFrame]:
        """
        OHLCV ma'lumotlarini yfinance orqali olish.
        Barcha Forex, Metal va Crypto symbollarini qo'llab-quvvatlaydi.

        Natija qisqa muddat (cache_ttl_sec) keshlanadi, bir vaqtdagi bir xil
        so'rovlar bitta tarmoq chaqiruviga birlashadi. closed_only=True bo'lsa,
        hali yopilmagan oxirgi sham olib tashlanadi. Qaytarilgan DataFrame har
        doim nusxa: chaqiruvchi keshni buzolmaydi.
        """
        key = (_to_yahoo(symbol), timeframe, int(limit))
        if self.cache_ttl_sec > 0:
            df = await self._cached_download(key, symbol, timeframe, limit)
        else:
            df = await self._download(symbol, timeframe, limit)
        if df is None:
            return None
        df = df.copy()
        if closed_only:
            df = drop_unclosed(df, timeframe, self._utcnow())
        return df

    async def _cached_download(self, key, symbol, timeframe, limit):
        hit = self._cache.get(key)
        if hit is not None and self._clock() - hit[0] < self.cache_ttl_sec:
            return hit[1]
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.ensure_future(self._load_and_store(key, symbol, timeframe, limit))
            self._inflight[key] = task
            task.add_done_callback(lambda _t, k=key: self._inflight.pop(k, None))
        # shield: bitta kutuvchi bekor qilinsa, boshqalar uchun yuklash to'xtamaydi
        return await asyncio.shield(task)

    async def _load_and_store(self, key, symbol, timeframe, limit):
        df = await self._download(symbol, timeframe, limit)
        if df is not None:
            now = self._clock()
            self._cache[key] = (now, df)
            if len(self._cache) > self.CACHE_MAX_ENTRIES:
                self._cache = {
                    k: v for k, v in self._cache.items() if now - v[0] < self.cache_ttl_sec
                }
        return df

    async def _download(self, symbol: str, timeframe: str, limit: int) -> Optional[pd.DataFrame]:
        ticker = _to_yahoo(symbol)
        yf_interval = TF_MAP.get(timeframe, "15m")
        need_resample = (timeframe == "4h")

        # 4h uchun ko'proq ma'lumot olish kerak
        if need_resample:
            fetch_limit = limit * 4 + 50
            fetch_tf = "1h"
        else:
            fetch_limit = limit + 50
            fetch_tf = yf_interval

        period = PERIOD_DAYS.get(timeframe, "8d")

        try:
            loop = asyncio.get_running_loop()
            df = await loop.run_in_executor(
                None, _fetch_sync, ticker, fetch_tf, period, fetch_limit
            )

            if df is None:
                logger.debug(f"[EXCHANGE] {symbol} ({ticker}): ma'lumot yo'q.")
                return None

            # 4h resample
            if need_resample:
                df = _resample_4h(df)

            if len(df) < 50:
                logger.debug(f"[EXCHANGE] {symbol}: yetarli sham yo'q ({len(df)} < 50)")
                return None

            # Oxirgi limit ta sham
            df = df.tail(limit)

            logger.debug(f"[EXCHANGE] {symbol} ({ticker}): {len(df)} ta sham olindi ✅")
            return df

        except Exception as e:
            logger.error(f"[EXCHANGE] {symbol} xato: {e}")
            return None

    def get_balance(self):
        """Hisob balansi (sim. demo uchun)."""
        return None

    def create_order(self, *args, **kwargs):
        """Order yaratish (sim. demo uchun)."""
        return None
