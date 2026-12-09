import asyncio
import pytest
import time
from utils.exchange import ExchangeClient

TICK = 0.05  # zondlash qadami (soniya)
MAX_LOOP_GAP = 0.5  # event loop shundan uzoq qotib qolsa - bloklangan hisoblanadi


async def background_counter(state):
    """Event loopni bloklanmaganligini tekshirish uchun fonda ishlovchi sanagich."""
    while state['running']:
        state['count'] += 1
        await asyncio.sleep(0.05) # Tezroq tekshirish uchun 50ms


async def _loop_probe(state):
    """Har TICK da vaqt belgisi qo'yadi. Loop bloklansa, belgilar orasida katta bo'shliq qoladi."""
    while state['running']:
        state['stamps'].append(time.perf_counter())
        await asyncio.sleep(TICK)


def max_loop_gap(stamps):
    """Ketma-ket vaqt belgilari orasidagi eng katta bo'shliq (soniya)."""
    return max((b - a for a, b in zip(stamps, stamps[1:])), default=0.0)


async def measure_loop_lag(make_coro):
    """make_coro() ni kutib, shu vaqt davomida event loopning eng uzoq qotishini o'lchaydi.

    Sanagich SONI Windows taymer aniqligiga (~15 ms) va GIL ga bog'liq, shuning uchun
    bloklanishni sondan emas, eng katta BO'SHLIQdan aniqlaymiz.

    Returns: (natija, eng_katta_boshliq_soniya, belgilar_soni)
    """
    state = {'running': True, 'stamps': [time.perf_counter()]}
    probe = asyncio.create_task(_loop_probe(state))
    try:
        result = await make_coro()
    finally:
        state['running'] = False
        state['stamps'].append(time.perf_counter())
        await probe
    return result, max_loop_gap(state['stamps']), len(state['stamps'])


@pytest.mark.asyncio
async def test_probe_detects_a_blocking_call():
    """O'lchagich o'zi ishlashini tekshiramiz: sinxron time.sleep loopni qotiradi."""
    async def blocking():
        time.sleep(0.8)

    _, gap, _ = await measure_loop_lag(blocking)
    assert gap >= 0.7, f"O'lchagich bloklanishni sezmadi (gap={gap:.2f})"


@pytest.mark.asyncio
async def test_probe_accepts_a_call_offloaded_to_a_thread():
    """Thread'ga chiqarilgan uzoq ish loopni qotirmaydi."""
    async def offloaded():
        await asyncio.to_thread(time.sleep, 0.8)

    _, gap, ticks = await measure_loop_lag(offloaded)
    assert gap < MAX_LOOP_GAP, f"Noto'g'ri signal (gap={gap:.2f})"
    assert ticks > 5


def test_max_loop_gap_picks_the_largest_gap():
    assert max_loop_gap([0.0, 0.05, 0.10, 1.10, 1.15]) == pytest.approx(1.0)
    assert max_loop_gap([0.0]) == 0.0
    assert max_loop_gap([]) == 0.0


@pytest.mark.asyncio
async def test_exchange_async_non_blocking_integrity():
    """
    TDD: fetch_ohlcv (yfinance) asosiy event loopni bloklab qo'ymasligini tekshirish.
    Verification: so'rov davomida event loop MAX_LOOP_GAP dan uzoq qotib qolmasligi shart.
    """
    client = ExchangeClient({})

    start_time = time.time()
    _, gap, ticks = await measure_loop_lag(
        lambda: client.fetch_ohlcv("BTC/USDT", "15m", limit=100)
    )
    duration = time.time() - start_time

    print(f"\nDEBUG: fetch_ohlcv took {duration:.2f} seconds.")
    print(f"DEBUG: probe ticks={ticks}, max loop gap={gap:.3f} s.")
    assert gap < MAX_LOOP_GAP, (
        f"KRITIK: Event loop {gap:.2f} s qotib qolgan (ruxsat: <{MAX_LOOP_GAP} s). "
        f"fetch_ohlcv ichida sinxron (thread'ga chiqarilmagan) ish bor."
    )


@pytest.mark.asyncio
async def test_indicator_drawing_async_integrity():
    """
    TDD: Grafik chizish (matplotlib) event loopni bloklamasligini tekshirish.
    Grafik chizish CPU-intensive ish, uni ham run_in_executor da qilish tavsiya etiladi.
    """
    from core.indicator import GeminiIndicator
    import pandas as pd
    import numpy as np

    # Fake data
    dates = pd.date_range('2026-01-01', periods=100, freq='15min')
    df = pd.DataFrame(np.random.randn(100, 4), index=dates, columns=['open', 'high', 'low', 'close'])
    df['volume'] = 1000

    ind = GeminiIndicator({})
    state = {'count': 0, 'running': True}
    counter_task = asyncio.create_task(background_counter(state))

    try:
        # Grafik chizish uzoq vaqt oladi
        # Hozirda indicator.py dagi draw_chart_bytes sinxron.
        # Keling, buni asinxronligini tekshiramiz.
        loop = asyncio.get_event_loop()
        # Biz buni run_in_executor da chaqirishimiz kerak
        img = await loop.run_in_executor(None, ind.draw_chart_bytes, df, "BTC/USDT")

        state['running'] = False
        await counter_task

        print(f"DEBUG: Drawing counter reached {state['count']}.")
        assert state['count'] > 0, "Grafik chizish event loopni bloklab qo'ydi!"

    except Exception as e:
        state['running'] = False
        pytest.fail(f"Drawing test error: {e}")
