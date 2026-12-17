# TP-Split tekshiruvi va tuzatishlar (XM, MT5)

Tekshirilgan oqim: signal -> `TradeManager.process_and_send_signal` / "3 ga bo'lib ochish" tugmasi ->
`MT5Client.open_trade_split_all_accounts` -> `open_trade` (har leg) -> `process_breakeven_and_partial` (SL -> BE).

## To'g'ri ishlagan qismlar (testlar bilan tasdiqlangan)
- BUY/SELL yo'nalishi, narx tomoni (BUY ask, SELL bid), signal SL va TP1/TP2/TP3 har legga to'g'ri yoziladi.
- Hajm broker `volume_step` bo'yicha bo'linadi. XM (qadam 0.01): 0.03 -> 3 leg, 0.02 -> TP1+TP2, 0.01 -> faqat TP2.
- Bir signal ichida 2- va 3-legni "takroriy kirish" bloklamaydi; keyingi signal bloklanadi.

## Topilgan va tuzatilgan xatolar
| # | Xato | Oqibat | Tuzatish |
|---|------|--------|----------|
| 1 | `mt5_dollar_sl` har leg hajmiga bo'linardi | 3 leg = $-SL ning 3 baravari xavf | `open_trade(..., dollar_basis_vol=butun hajm)` |
| 2 | Narx TP1 dan o'tib ketgan (eskirgan signal) bo'lsa ham bitim ochishga urinish | TP1 leg rad etiladi, runnerlar darrov BE ga tushadi | TP1 yaroqsiz bo'lsa savdo ochilmaydi, sabab xabarda |
| 3 | SL narxning noto'g'ri tomonida yoki stops-level ichida | Brokerdan "Invalid stops" | Oldindan tekshiruv, aniq xabar |
| 4 | TP broker stops-level ichida bo'lsa shu leg rad etilardi, hajm yo'qolardi | Pozitsiya xavfi noto'g'ri taqsimlanadi | Yaroqsiz TP tashlanadi, hajm qolganlarga bo'linadi |
| 5 | SL -> BE brokerda o'tmasa leg "bajarildi" deb belgilanardi | Runner BE siz qolardi | Split legda BE o'tguncha qayta uriniladi (xabar bir marta) |
| 6 | `positions_get()` None qaytsa kuzatuv o'chirilardi | BE umuman ishlamaydi | Sikl o'tkazib yuboriladi |
| 7 | SL allaqachon BE dan yaxshi bo'lsa ham BE ga qaytarilardi | Himoya yomonlashardi | Yaxshi SL ga tegilmaydi |
| 8 | Broker "No changes" javobi xato hisoblanardi | Keraksiz qayta urinish | Muvaffaqiyat deb olinadi |

## Testlar
`python tests/test_tp_split.py` — 21 test (7 oldingi + 14 yangi). Yangi testlardan 8 tasi eski kodda qizil edi.

## Cheklov
Foyda kafolati yo'q: kod faqat qoidalar bo'yicha to'g'ri ochish va himoyani ta'minlaydi.

## Tiklash eslatmasi (2026-12-17)
Kod zip orqali lokal fayllar ustiga yozilganda `utils/mt5_client.py`, `utils/database.py` va `utils/telegram.py` dagi TP-split qismi yo'qolgan edi. Tiklash testlar va `core/manager.py` asosida qilindi:
- `$-SL` butun signal hajmi bo'yicha hisoblanadi (`open_trade(..., dollar_basis_vol=umumiy_hajm)`); `$-TP` split leglarda e'tiborga olinmaydi (har leg o'z TP sida yopiladi).
- Telegram: `mt5_open_split:<hash>` (3 ga bo'lib) va `mt5_open_tp:<hash>:<1|2|3>` (bitta TP). TP1 leg kuzatuvga yozilmaydi, TP2/TP3 `no_partial=1` bilan yoziladi.
- Sinov: `tests/test_tp_split.py` (21) va `tests/test_telegram_tp_buttons.py` (17).
