# 🧬 TITAN SMC SIGNAL BOT — GENETIK KOD (loyihani noldan tiklash uchun to'liq tavsif)

> **Holat:** 2026-12-17. Bu fayl `MJ_TRADING_BOT` (Titan V27.2) ning *ikki qismdan iborat* tavsifi:
> **(1) qo'lda yozilgan** bo'limlar (nima uchun va qanday: oqimlar, formulalar, qoidalar) va
> **(2) avtomatik** bloklar (`<!-- AUTO:... -->`: modullar, funksiya imzolari, jadvallar, tugmalar, sozlamalar, testlar).
> Avtomatik bloklar koddan chiqariladi va `tests/test_genetic_code.py` ularning eskirmasligini tekshiradi.
> Kod o'zgarsa: `python scripts/genetic_index.py --write` (qo'lda yozilgan matnga tegmaydi).
>
> Obuna/litsenziya tizimi (`license_server.py`, admin va mijoz ilovalari) alohida faylda: `obuna_tizimi_genetik_kod.md`.
> Qo'shimcha manbalar: `ARCHITECTURE.md` (modullar va 40 dan ortiq invariant), `PATCH_NOTES.md` (o'zgarishlar tarixi),
> `YORIQNOMA.md` (foydalanuvchi qo'llanmasi), `tests/` (bajariladigan spetsifikatsiya).

---

## 0. Qanday ishlatiladi

Quyidagi promptni sun'iy intellektga bering va shu faylni (butunligicha) ilova qiling.

```text
Sen Senior Python dasturchisan (asyncio, pandas, SQLite, Flask, aiohttp, MetaTrader5, Telegram Bot API).
Ilovadagi GENETIK_KOD.md faylidan "Titan SMC Signal Bot" ni NOLDAN qur.
Qoidalar:
1. Avval 11-bo'limdagi tartib bo'yicha ishla: har bosqichda AVVAL test yoz (qizil), keyin kod (yashil).
2. Sof funksiyali modullarni (sizning "utils/*" ro'yxatidagi) tarmoq, baza va soatdan ajrat; testlarda soatni va tarmoqni soxtalashtir.
3. 7-bo'limdagi formulalarni aynan shunday amalga oshir (yaxlitlash yo'nalishi, tengsizlik belgilari muhim).
4. 10-bo'limdagi invariantlarni buzma. Sirlar faqat .env da; kodga token/kalit yozma.
5. 3, 5 va 9-bo'limlardagi avtomatik ro'yxatlarda nomi bor har bir modul, jadval, callback va sozlama mavjud bo'lsin.
6. Nimani tekshirib bo'lmasligini (12-bo'lim) halol ayt: MT5, Telegram, Yahoo haqiqiy muhitda sinalmaguncha "ishlaydi" dema.
7. Oxirida to'liq testni yurgiz va natijani yoz.
```

**Eslatma.** Funksiya imzolari va jadvallar avtomatik ro'yxatda *aniq*; algoritm tafsilotlari esa shu faylning
7–8-bo'limlarida. Ro'yxatdagi har bir ochiq funksiyaning xulq-atvori `tests/` dagi mos test faylida bajariladigan
ko'rinishda yozilgan (11-bo'limdagi testlar indeksi).

---

## 1. Maqsad va chegaralar

**Titan** — forex, oltin va kripto uchun **Smart Money Concepts (SMC)** asosida signal beruvchi Telegram boti.
U bozor ma'lumotini (Yahoo Finance) o'qiydi, SMC strukturasini (BOS, Sweep, CHoCH, FVG, Order Block) topadi,
signalni bir necha darvozadan (yangilik, sessiya, intizom, psixologiya, takror) va AI (Gemini yoki Claude) tekshiruvidan
o'tkazadi, Telegramga yuboradi, ixtiyoriy ravishda MetaTrader 5 da savdo ochadi (risk bo'yicha lot, TP-split, Auto-BU) va
natijani virtual (sham high/low) hamda MT5 haqiqiy yopilishi bo'yicha qayd etadi.

**Asosiy qismlar:**

| Qism | Fayl(lar) | Vazifa |
|---|---|---|
| Orkestrator | `bot.py` (`GeminiBot`) | Hamma halqalar (skaner, monitor, AI, webhook, ogohlantirishlar) |
| Signal mantig'i | `core/indicator.py`, `core/smc_tools.py`, `core/patterns.py` | SMC signal generatori |
| Menejer | `core/manager.py` (`TradeManager`) | Signalni saqlash, xabar, MT5 avto-savdo, tugmalar |
| Ma'lumot | `utils/exchange.py`, `core/watcher.py` | Yahoo OHLCV, yuqori oyna (HTF) trendi |
| Telegram | `utils/telegram.py` (`TelegramNotifier`) | Menyular, tugmalar, foydalanuvchi va obuna boshqaruvi |
| MT5 | `utils/mt5_client.py` (`MT5Client`) | Hisoblar, lot, risk himoyalari, savdo ochish/yopish, BU |
| Baza | `utils/database.py` (`DatabaseManager`) | SQLite: signallar, tarix, sozlamalar, foydalanuvchilar, MT5 kuzatuvi |
| Dashboard | `utils/dashboard.py`, `templates/index.html` | Flask (port 8080), `/webhook`, grafiklar |
| Soya jurnali | `utils/shadow_journal.py`, `utils/shadow_jsonl.py` | AI tasdiq/rad natijalari statistikasi |
| Litsenziya | `license_server.py` (port 8090) va ilovalar | Obuna, kalitlar (alohida genetik kod fayli). Admin panel (`mj_trading_admin.py`) FAQAT 8090 ga ulanadi: 8080 botning dashboardi, unda `/admin/*` yo'q; xatolarni `utils/admin_errors.py` tushuntiradi. Mijoz ilovasi (`mj_trading_client.py`) ishga tushirgichni `utils/launcher_path.py` orqali qidiradi (`bot.bat`, `bot_bat.bat`, `bot_start.bat`; ilova papkasi va 2 daraja yuqori) |

**Chegaralar (shartnoma):**
- Dastur **foyda kafolatlamaydi**; u qoidalar bo'yicha signal topadi va himoyalarni ta'minlaydi.
- Signal sifati (`quality`) — ballar yig'indisi (7.2), ehtimol emas.
- Yahoo ma'lumoti kechikishi/cheklovi mumkin; MT5 va Telegram faqat haqiqiy muhitda to'liq tekshiriladi (12-bo'lim).

---

## 2. Texnologiyalar va ishga tushirish

- **Til:** Python 3.9+ (Windows 10/11 va Linux/AWS EC2). Asinxron: `asyncio`, `aiohttp`; bloklovchi ishlar `run_in_executor` da.
- **Kutubxonalar (`requirements.txt`, versiyalari qotirilgan):** pandas, numpy, yfinance, mplfinance/matplotlib (grafik),
  python-dotenv, pyyaml, psutil, MetaTrader5 (faqat Windows), google-genai (Gemini), anthropic (Claude, ixtiyoriy),
  requests, aiohttp, flask, telethon (kanal o'qish), PyPDF2/pypdf/python-docx/openpyxl (RAG), fastapi/uvicorn/kivy (litsenziya
  serveri va mobil ilovalar), pytest/pytest-asyncio.
- **Ishga tushirish:**
  ```text
  python -m venv .venv && .venv\Scripts\activate        (Linux: source .venv/bin/activate)
  pip install -r requirements.txt
  copy .env.example .env  (Linux: cp), qiymatlarni FAQAT .env ga yozing; config/settings.yaml ni sozlang
  python bot.py            # asosiy bot (Windows: bot_start.bat / bot_bat.bat; to'xtatish: bot_stop_bg.bat)
  python bot_watchdog.py   # ixtiyoriy: bot to'xtasa qayta ishga tushiradi (data/heartbeat.txt ni kuzatadi)
  python license_server.py # ixtiyoriy: obuna serveri (8090)
  ```
- **Jarayon modeli:** asosiy oqim `asyncio.run(GeminiBot().run())`; Flask dashboard alohida *daemon thread* da (`0.0.0.0:8080`),
  `PYTHONANYWHERE_DOMAIN` o'rnatilgan bo'lsa yoqilmaydi. Oqimlararo holat `bot_state` (lug'at) + `threading.Lock`.
- **Holat fayllari:** `data/bot_state.json`, `data/extras_state.json` (atomik yoziladi), `data/heartbeat.txt`,
  `.tg_offset` (Telegram offset), `logs/bot_data.db` (SQLite), `data/shadow_journal.db`, `logs/bot.log`.

---

## 3. Papka tuzilmasi va modullar

```text
bot.py                 orkestrator           core/        signal mantig'i, menejer, watcher, optimizator
config/settings.yaml   asosiy sozlamalar     utils/       sof funksiyalar + I/O adapterlar (MT5, Telegram, baza, AI)
data/  logs/           holat va loglar       scripts/     CLI vositalar (backtest, hisobot, tekshiruv)
templates/ static/     dashboard             tests/       har modul uchun test fayllari (bajariladigan spetsifikatsiya)
bilim_bazasi/          RAG bilim bazasi      docs/        qo'shimcha hujjatlar
```

**Qatlam qoidasi:** `core/` va sof `utils/*` modullar tarmoqqa/bazaga/soatga tegmaydi (testlanadi); I/O faqat
`utils/exchange.py`, `utils/telegram.py`, `utils/mt5_client.py`, `utils/database.py`, `utils/ai_engine.py`, `utils/news.py`,
`utils/dashboard.py`, `bot.py` da.

### Modullar va ochiq funksiyalar (avtomatik)

<!-- AUTO:modules -->
**Root (loyiha ildizi)**

```text
backtest.py
    class SMCBacktester  # SMC Strategiyasi uchun professional Backtest dvigateli.
        def __init__(self, config_path: str, initial_balance: float = 1000.0)
        def run(self, symbol: str, timeframe: str = '15m', days: int = 60)
backtest_100_signals.py
    async def run_backtest()
bot.py
    class GeminiBot
        def __init__(self)
        def _get_kb_files(self)  # bilim_bazasi papkasidagi fayllar ro'yxatini olish
        def _default_chat_id(self)  # Dashboarddan kelgan so'rov natijasi uchun: birinchi admin (yo'q bo'lsa None).
        async def _handle_ai(self, req)
        async def _ai_loop(self)  # AI so'rovlarini qayta ishlash loopi
        async def _process_pending_signals(self, symbol, df)  # Ochiq qolgan signallarni jonli tahlil qilish (Timeout va Breakeven)
        async def _market_loop(self)
        async def _scan_symbol(self, s)  # Bitta simvolni skanerlaydi (ma'lumot, kutilayotgan signallar, MTF, signal, yuborish).
        async def _scan_all(self)  # Simvollarni parallel (cheklangan) skanerlaydi.
        def _signal_cooldown_window(self)  # Bir xil (simvol, yo'nalish) setup qayta ko'rib chiqilmaydigan oyna (daqiqa).
        def _utcnow(self)
        def _today_rows(self)  # Bugungi signallar (zararlarni sanash uchun). Baza xatosida: bo'sh.
        async def _open_exposure_list(self)  # Ochiq deb hisoblanadigan (simvol, yo'nalish) lar: PENDING signallar + MT5 pozitsiyalari.
        async def _notify_daily_lock(self, note)  # Kunlik to'xtatgich haqida kuniga bir marta xabar beradi.
        async def _notify_psychology(self, note)  # Psixologiya himoyasi haqida kuniga bir marta xabar beradi (faqat 'block' rejimi).
        @staticmethod def _chase_distance(sig, df)  # Narx Fibo kirish zonasidan necha ATR uzoqlashgan (oxirgi 100 sham diapazoni).
        async def _psychology_gate(self, symbol, sig, df)  # Psixologiya darvozasi (D3, v27.5 g'oyasi): ketma-ket zarar, overtrading, FOMO.
        async def _book_gates(self, symbol, direction)  # Kitob darvozalari: sessiya -> kunlik 2-SL to'xtatgichi -> korrelyatsiya.
        @staticmethod def _tag_reason(sig, info)  # Signal 'Asos' qatoriga sessiya belgisini qo'shadi (sessiya filtri yoqilgan bo'lsa).
        def _book_context(self, symbol, direction, info)  # AI baholash so'roviga qo'shiladigan kitob qoidalari va joriy holat.
        async def _session_reminder_tick(self, now=None)  # Killzone boshida tekshiruv ro'yxatini bir marta yuboradi (kuniga har zona uchun).
        async def _session_reminder_loop(self)
        async def _news_blocks(self, symbol)  # Shu instrumentga hozir ta'sir qiladigan yuqori ta'sirli yangiliklar (xatoda: bo'sh).
        async def _notify_ai_error(self, symbol, safe_text)  # AI ishlamaganini xabar qiladi, lekin 30 daqiqada bir martadan ko'p emas.
        async def _review_signal(self, s, sig, df)  # Skaner signalini tekshiradi. (holat, ai_sababi) qaytaradi.
        def _dashboard_chart(self, s, sig, df)  # AI o'chiq bo'lsa ham monitoring oynasi uchun signal grafigi (PNG bayt yoki None).
        async def _publish_analysis(self, symbol, sig, df, chart_bytes, ai_label, ai_text)  # Grafik PNG sini static/charts ga saqlaydi va bot_state["symbols"][simvol] ni yangilaydi.
        def _write_analysis_state(self, symbol, now, url, ai_text, summary=None, ai_verdict=None)  # bot_state["symbols"][simvol] kartasiga tahlil natijasini yozib, holatni saqlaydi.
        @staticmethod def _sanitize_sym(sym) -> str  # Simvolni fayl nomi uchun xavfsiz shaklga keltiradi (v27.6 nomi: 'EUR/USD' -> 'EUR_USD').
        def _update_symbol_dashboard(self, s, sig, chart_bytes=None, ai_reason="", ai_verdict="PENDING")  # Monitoring kartasini sinxron yangilaydi (v27.6 nomi; async varianti ``_publish_analysis``).
        def _store_ai_result(self, symbol, req_type, img, text)  # «Analiz so'rash» natijasi (matn + grafik) kuzatuvdagi simvol kartasiga ham tushadi (v27.6).
        async def _refresh_dashboard_state(self)  # bot_state["risk"] (kunlik/haftalik/umumiy DD, kill-switch) va ["shadow_stats"] ni yangilaydi.
        async def _dashboard_state_loop(self)  # Har 30 soniyada risk va soya statistikasini yangilaydi (kill-switch ogohlantirishi ham shu yerdan).
        def _shadow_record(self, symbol, verdict, direction, entry, sl, tp1, tp2=None, quality=None)  # Signalni soya jurnaliga yozadi (AI hukmi bilan). Xato botni to'xtatmaydi.
        def _on_mt5_fill(self, symbol, direction, price)  # MT5 bitimi ochilganda (MT5Client.on_fill): haqiqiy narx va slippage jurnalga yoziladi.
        def _wire_shadow_hooks(self)  # Barcha MT5Client larga on_fill ilgagini o'rnatadi (Telegram va TradeManager).
        async def _shadow_outcome_tick(self)  # Ochiq soya signallarini sham high/low bo'yicha hal qiladi (WIN=+RR, LOSS=-1R).
        async def _shadow_loop(self)  # Har 5 daqiqada ochiq soya signallarini yangilaydi.
        def _apply_evolution(self, history, settings_path='config/settings.yaml')  # Genetik optimizator taklifini xavfsiz qo'llaydi (qarang: utils/optimizer_guard.py).
        async def _news_loop(self)  # Fundamental yangiliklarni kuzatish va xabar berish
        async def _reconcile_signals_with_mt5(self) -> int  # PENDING signallarni MT5 dagi HAQIQIY yopilgan bitim natijasi bilan yopadi.
        async def _monitor_loop(self)  # Virtual Monitoring: Berilgan signallarning natijasini (SL/TP) tekshirib boradi
        async def _process_webhook_item(self, item, now=None)  # Bitta webhook yozuvi: eskirganlik -> tekshiruv -> AI -> manager. Holat qaytaradi:
        async def _handle_webhook_batch(self, now=None)  # Navbatdagi webhook yozuvlarini qayta ishlaydi; yuborilganlar sonini qaytaradi.
        async def _webhook_loop(self)  # Dashboard /webhook orqali kelgan signallarni o'qib AI tasdiqlash uchun jo'natish.
        async def _heartbeat_loop(self)  # Sprint 1 #3: Bot ishlab turganini tasdiqlash (har 5 daqiqada log, har 1 soatda xabar).
        async def _alert_hit(self, key, sym, target, state, now)  # True: daraja kesib o'tildi/yetildi; False: yo'q; None: narx olinmadi.
        async def _check_price_alerts(self, now=None)  # Barcha price alertlarni bir marta tekshiradi (testlanadigan, tsiklsiz).
        async def _price_alert_loop(self)  # Price Alert: har 30 soniyada daraja kesib o'tilganini tekshirish.
        async def run(self)
bot_watchdog.py — bot_watchdog.py - dasturni 24/7 ishlatish uchun nazoratchi (watchdog).
    def now_str() -> str
    def fmt_duration(seconds: float) -> str
    def compute_delay(fails: int, base: float, maximum: float) -> float  # `fails` ta yiqilishdan keyingi kutish: base, 2*base, 4*base ... maximum.
    class Backoff  # Tez-tez yiqilsa kutishni oshiradi; `stable_after` soniya ishlasa, tiklaydi.
        def __init__(self, base: float, maximum: float, stable_after: float) -> None
        def next_delay(self, uptime: float) -> float
    def pid_alive(pid: int) -> bool
    def has_console() -> bool  # Windows: bu jarayon konsolga (yashirin bo'lsa ham) ulanganmi?
    def kill_tree(pid: int) -> None  # Jarayonni va uning bolalarini majburan to'xtatadi.
    def terminate_process(proc: subprocess.Popen, grace: float) -> None  # Avval muloyim signal (Windows: CTRL_BREAK, Linux: SIGTERM), keyin majburan.
    class KillOnCloseJob  # Windows: watchdog har qanday yo'l bilan o'lsa (taskkill /F, yiqilish),
        def __init__(self) -> None
        def assign(self, proc: subprocess.Popen) -> None
        def close(self) -> None
    def read_pid(path: Path) -> int
    def read_json(path: Path) -> dict
    def write_json_atomic(path: Path, data: dict) -> None
    def remove_quietly(path: Path) -> None
    class SafeRotatingFileHandler(RotatingFileHandler)  # Windows'da fayl boshqa dastur (masalan `Get-Content -Wait`) tomonidan ochiq
        def __init__(self, *args, **kwargs) -> None
        def shouldRollover(self, record) -> int
        def doRollover(self) -> None
    def tail_lines(path: Path, count: int) -> List[str]  # Fayldagi oxirgi `count` qatorni qaytaradi (katta faylni to'liq o'qimaydi).
    def filter_errors(lines: List[str]) -> List[str]
    def follow(path: Path, emit: Callable[[str], None], stop: threading.Event, poll: float = 0.5, errors_only: bool = False) -> None  # `tail -f`: yangi qatorlarni `emit` ga beradi. Fayl aylantirilsa davom etadi.
    class Paths
    def make_paths(log_dir: Path, name: str) -> Paths
    class Options
        def to_json(self) -> dict
        @classmethod def from_json(cls, data: dict) -> "Options"
        def script_path(self) -> Path
        def validate(self) -> Optional[str]
    def build_run_argv(opts: Options) -> List[str]  # `start` fonda `run` ni shu sozlamalar bilan ishga tushirishi uchun argv.
    class Supervisor
        def __init__(self, opts: Options, install_signals: bool = False) -> None
        def run(self) -> int
    def cmd_run(opts: Options) -> int
    def cmd_start(opts: Options) -> int
    def cmd_stop(opts: Options, timeout: float) -> int
    def cmd_restart(opts: Options, timeout: float) -> int
    def cmd_status(opts: Options) -> int
    def cmd_logs(opts: Options, lines: int, follow_mode: bool, errors_only: bool) -> int
    def build_parser() -> argparse.ArgumentParser
    def main(argv: Optional[List[str]] = None) -> int
build_vectors.py
    async def start_indexing()
check_db.py
check_pending.py
    def check()
check_signals_now.py
convert_docx_to_pdf.py
    def install_and_import(package)
    def convert_docx_to_pdf(docx_path, pdf_path)
extract_pdf.py
license_server.py
    def generate_secure_license_key(machine_id: str = "", plan_name: str = "1 Oy") -> str  # Trenddagi HMAC-SHA256 imzoli, buzib bo'lmaydigan litsenziya kaliti: MJ-XXXX-XXXX-CCCC.
    def verify_key_signature(license_key: str, plan_name: str) -> bool  # Kalitning HMAC-SHA256 nazorat summasini tekshirish.
    def get_conn()
    def init_db()
    class VerifyReq(BaseModel)
    class CreateKeyReq(BaseModel)
    class StatusReq(BaseModel)
    class LicenseDeleteReq(BaseModel)
    class SettingsReq(BaseModel)
    class PaymentActionReq(BaseModel)
    def public_config()  # Mijoz ilovasi uchun ochiq sozlamalar (bot tokeni yashirin qoladi).
    def verify_license(req: VerifyReq)
    def activate_license_endpoint(req: VerifyReq)  # Mijoz ilovasi uchun /api/activate endpointi.
    async def upload_payment(client_name: str = Form(...), machine_id: str = Form(""), plan_name: str = Form("1 Oy"), file: UploadFile = File(...))
    def admin_get_settings(x_admin_secret: str = Header(""))
    def admin_save_settings(req: SettingsReq, x_admin_secret: str = Header(""))
    def admin_list_licenses(x_admin_secret: str = Header(""))
    def admin_create_license(req: CreateKeyReq, x_admin_secret: str = Header(""))
    def admin_set_status(req: StatusReq, x_admin_secret: str = Header(""))
    def admin_delete_license(req: LicenseDeleteReq, x_admin_secret: str = Header(""))
    def admin_clear_licenses(x_admin_secret: str = Header(""))
    def admin_list_payments(x_admin_secret: str = Header(""))
    def admin_payment_image(payment_id: int, x_admin_secret: str = Header(""))
    def admin_approve_payment(req: PaymentActionReq, x_admin_secret: str = Header(""))
    def admin_reject_payment(req: PaymentActionReq, x_admin_secret: str = Header(""))
    def admin_clear_payments(x_admin_secret: str = Header(""))
mj_admin_mobile.py — MJ_TRADING — Mobil Admin Panel (Android APK / Kivy)
    def ensure_local_license_server(server_url: str, force_restart: bool = False)  # Windows'da lokal license_server.py ni avtomatik ishga tushirish / qayta yuklash (Android'da o'tkazib yuboradi)…
    def normalize_server_url(raw: str) -> str
    def normalize_bot_url(raw: str) -> str
    class MJAdminMobileApp(App)
        def build(self)
        def refresh_all(self)
        def open_create_license_popup(self)
        def confirm_clear(self, target: str, question: str)
        def save_settings(self)
mj_client_mobile.py — MJ_TRADING — Mobil Mijoz Ilovasi (Android APK / Kivy)
    def normalize_server_url(raw: str) -> str
    class MJClientMobileApp(App)
        def build(self)
        def refresh_remote_async(self)
        def activate_license(self)
        def open_obuna_bot(self)
        def open_admin_tg(self)
        def save_personal_keys(self)
        def choose_receipt(self)
mj_trading_admin.py
    def normalize_bot_url(raw: str) -> str
    def ensure_local_license_server(server_url: str, force_restart: bool = False)
    def normalize_server_url(raw: str) -> str
    class MJAdminApp(tk.Tk)
        def __init__(self)
        def create_key(self)
        def set_lic_status(self, status: str)
        def open_shot(self)
        def approve_payment(self)
        def reject_payment(self)
        def save_settings(self)
        def clear_list(self, target: str)
        def refresh_all(self)
mj_trading_client.py
    def normalize_server_url(raw: str) -> str
    def get_machine_id() -> str
    class MJTradingClientApp(tk.Tk)
        def __init__(self)
        def fetch_remote_config(self)
        def open_bot_link(self)
        def open_admin_tg(self)
        def open_admin_email(self)
        def refresh_license_status(self)
        def activate_license(self)
        def save_api_keys(self)
        def pick_screenshot(self)
        def submit_payment(self)
        def launch_bot(self)
monthly_audit_backtest.py — monthly_audit_backtest.py
    async def run_full_monthly_audit()
run_backtest.py
    async def run_historical_test()
show_signal_preview.py — tests/show_signal_preview.py
    def show_preview()
simulate_signal_test.py — simulate_signal_test.py
    def generate_bullish_bos_data()  # Signallar chiqishi uchun ideal 'Bullish SMC Pullback' ma'lumotlarini yaratish.
    def run_test()
watchdog.py — watchdog.py — Sprint 2 #6
    def get_last_heartbeat()
    def start_bot()
    def main()
```

**core/**

```text
core/__init__.py
core/genetic_optimizer.py
    class GeneticStrategyOptimizer  # 🧬 GENETIK KOD: Strategiya parametrlarini evolyutsiya qilish.
        def __init__(self, population_size=10)
        def fitness(self, dna, trade_history)  # 🎯 Fitness funksiyasi: Ushbu DNK qanchalik foyda keltirdi?
        def evolve(self, trade_history)  # 🚀 Evolyutsiya: Eng yaxshi DNKlarni tanlash va yangi avlod yaratish.
core/indicator.py
    class Signal
    class GeminiIndicator  # SMC (Smart Money Concepts) Quant-Grade Signal Generator.
        def __init__(self, config: dict)
        def draw_chart_bytes(self, df: pd.DataFrame, symbol: str, signal: Optional[Signal] = None) -> bytes  # OHLCV ma'lumotlarini rasmga (bytes) aylantirib beradi.
        def generate_signal(self, df: pd.DataFrame, symbol: str, tf: str = '15m', loss_streak: int = 0, htf_df: Optional[pd.DataFrame] = None) -> Optional[Signal]
core/manager.py
    class TradeManager  # Sprint 1 + MT5 Integratsiyasi:
        def __init__(self, config, db, notifier)
        def _signal_hash(self, sym: str, direction: str, entry: float) -> str
        def _is_duplicate(self, sym: str, direction: str, entry: float) -> bool
        def _get_effective_risk(self) -> float
        def _handle_auto_results(self, results, sym, sig, target_tp) -> str  # Hisob bo'yicha natijalarni xabarga aylantiradi.
        def _handle_split_results(self, results, sym, sig) -> str  # TP1/TP2/TP3 split natijalarini kuzatuvga yozadi va Telegram matnini qaytaradi.
        async def process_and_send_signal(self, sym, sig, state, ai_reason=None, chart_buf=None)
        def handle_loss(self)
        def handle_win(self)
core/patterns.py — Sham shakllari (sof funksiyalar; faqat open/high/low/close ustunlari kerak).
    def is_bullish_engulfing(df: pd.DataFrame, idx: int = -1, full: bool = False) -> bool  # Oldingi ayiq sham tanasini ko'tarilgan sham tanasi qamraydi.
    def is_bearish_engulfing(df: pd.DataFrame, idx: int = -1, full: bool = False) -> bool
    def is_hammer(df: pd.DataFrame, idx: int = -1) -> bool  # Uzun pastki soya (tanadan kamida 2 baravar), kichik tana yuqorida.
    def is_shooting_star(df: pd.DataFrame, idx: int = -1) -> bool  # Uzun yuqori soya, kichik tana pastda.
    def is_doji(df: pd.DataFrame, idx: int = -1) -> bool  # Ikkilanish shami: tana diapazonning 10% idan kam.
    def is_morning_star(df: pd.DataFrame, idx: int = -1) -> bool
    def is_evening_star(df: pd.DataFrame, idx: int = -1) -> bool
    def is_three_soldiers(df: pd.DataFrame, idx: int = -1) -> bool
    def is_three_crows(df: pd.DataFrame, idx: int = -1) -> bool
    def detect_patterns(df: pd.DataFrame, idx: int = -1) -> Dict[str, object]  # {'bullish': [...], 'bearish': [...], 'indecision': bool} (oxirgi sham uchun).
core/smc_tools.py — SMC vositalari (sof funksiyalar: tarmoq, baza, soat va tasodifiylikka bog'liq emas).
    def atr_value(df: pd.DataFrame, period: int = 14) -> float  # O'rtacha haqiqiy diapazon (ATR). Ma'lumot yetmasa 0.0.
    def fib_price(p0: float, p1: float, level: float) -> float  # Fibo asbobi: 0 daraja = p0, 1 daraja = p1. level > 1: p1 dan keyingi kengayish.
    def pivot_flags(df: pd.DataFrame, n: int) -> Tuple[pd.Series, pd.Series]  # ph[i] True <=> (i - n)-sham ikki tomonida n tadan shamdan baland va i-shamda tasdiqlanadi.
    def confirmed_pivots(df: pd.DataFrame, n: int) -> Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]  # Tasdiqlangan pivot high/low lar: [(sham o'rni, narx), ...] (eskidan yangiga).
    def market_structure(df: pd.DataFrame, n: int = 5) -> str  # 'bullish' (HH+HL) | 'bearish' (LH+LL) | 'range' (aralash yoki pivot yetmaydi).
    def choch_flags(df: pd.DataFrame, n: int = 5) -> Dict[str, object]  # CHoCH: oldingi struktura QARSHI tomonga qarab, joriy sham oxirgi pivotni yopilish bilan sindirdi.
    def find_order_block(df: pd.DataFrame, direction: str, atr: float, strength: float = 1.5, lookback: int = 60, search_back: int = 5) -> Optional[Dict]  # Eng yangi yaroqli Order Block (yoki None).
    def pullback_setup(df: pd.DataFrame, atr: float, n: int = 5, max_age: int = 20, zone: Sequence[float] = (0.5, 0.786), min_rr: float = 1.5, require_pattern: bool = True, sl_buffer_atr: float = 0.1, lookback: int = 60, ob_strength: float = 1.5, targets: Sequence[float] = (1.272, 1.618, 2.0)) -> Optional[Dict]  # BOS dan keyin POI ga qaytish (kitob kirish modeli). BUY yoki SELL setup, yo'q bo'lsa None.
    def fibo_engulfing_setup(df: pd.DataFrame, atr: float, lookback: int = 30, max_age: int = 10, zone: Sequence[float] = (0.382, 0.786), min_rr: float = 1.5, sl_buffer_atr: float = 0.1, full: bool = True) -> Optional[Dict]  # Fibo+Engulfing setup (SELL: kitobdagidek; BUY: uning ko'zgudagi aksi) yoki None.
core/watcher.py
    class MarketWatcher  # Bozor ma'lumotlarini kuzatish va MTF tahlil moduli
        def __init__(self, config: dict, exchange_client)
        async def load_symbol_data(self, symbol: str, bot_state, state_lock) -> Optional[pd.DataFrame]  # Birjadan OHLCV ma'lumotlarini asinxron olish va dashboardni yangilash
        async def get_ltf_data(self, symbol: str, tf: str = '5m') -> Optional[str]  # Skalping uchun pastki timeframe ma'lumotlarini asinxron olish
        def htf_timeframe(self) -> str  # Skaner oynasidan qat'iy yuqori oyna (yoki `mtf.higher_tf` qo'lda berilgan bo'lsa shu).
        async def get_htf_trend(self, symbol: str) -> Optional[str]  # Yuqori timeframe trendini aniqlash (Asinxron MTF PRO)
        def update_mtf_cache(self, symbol: str, htf_trend: str, state_lock)  # MTF trendini keshda yangilash
        def get_cached_trend(self, symbol: str) -> Optional[str]
```

**utils/**

```text
utils/__init__.py
utils/admin_errors.py — Admin panel (mj_trading_admin.py) xatolarini tushunarli o'zbekcha xabarga aylantirish.
    def explain_http_error(status: int, body: str, url: str) -> str  # HTTP xatosi -> foydalanuvchiga tushunarli qisqa matn (xom HTML ko'rsatilmaydi).
utils/ai_engine.py
    def parse_verdict(text) -> str  # AI javobini 'approved' | 'rejected' | 'error' ga ajratadi.
    class AIEngine
        def __init__(self, api_keys=None, model_name="models/gemini-2.5-flash")
        def setup_client(self)  # Yangi SDK Client sozlash
        def setup_personas(self)
        async def get_analysis(self, prompt: str, context_type: str = "technical", image_bytes: bytes = None, provider: str = "GEMINI", rag_query: str = None) -> str
        async def evaluate_trade_signal(self, signal_data: dict, image_bytes: bytes = None, provider: str = "GEMINI") -> tuple[bool, str]  # Signalni SMC bo'yicha professional tahlil qilish.
utils/analytics.py
    def generate_trade_report(bot_state=None)  # Tarixiy signallarni bazadan o'qib, AI tahlili uchun matnli hisobot yaratadi.
utils/backtest_r.py — Halol R-asosli backtest: signal -> natija (R) -> kutilma va ishonch oralig'i.
    class Trade  # Bitta yakunlangan savdo. ``risk_frac`` = |kirish - SL| / kirish.
        def cost_r(self, cost_bps: float) -> float  # Aylana (kirish+chiqish) xarajat, bazis punktida, R birligida.
        def r_net(self, cost_bps: float) -> float  # Xarajat ayirilgan R.
    def make_trade(*, symbol: str, direction: str, signal_time: pd.Timestamp, entry: float, sl: float, tp1: float, quality: float, kind: str, exit_price: float, bars_held: int) -> Trade  # Maydonlardan ``Trade`` yasaydi: R (``compute_r`` bilan) va risk ulushi.
    def resolve_trade(direction: str, sl: float, tp1: float, future: Any, max_hold: int) -> Optional[Tuple[str, float, int]]  # Signaldan KEYINGI shamlar bo'yicha natija: (kind, chiqish narxi, ushlab turish).
    def normalize_ohlcv(raw: Any) -> Any  # Turli manbalarni (ccxt, CSV, yfinance) bitta shaklga keltiradi.
    def resample_ohlc(df: Any, rule: str) -> Any  # OHLC ni yuqori oynaga yig'adi (masalan '1h', '4h'); bo'sh davrlar tashlanadi.
    def bar_delta(df: Any) -> pd.Timedelta  # Sham davomiyligi: indeks farqlari medianasi (dam olish kunlariga bardoshli).
    def make_htf_slicer(htf_df: Any, tail: int = 250) -> Callable[[pd.Timestamp], Optional[Any]]  # ``t -> t gacha YOPILGAN oxirgi `tail` ta HTF sham`` (yo'q bo'lsa ``None``).
    class CollectResult  # Bitta instrument bo'yicha yig'ish natijasi va hisoblagichlar.
    def collect_trades(df: Any, symbol: str, generate: Callable[[Any, str, Optional[Any]], Optional[Any]], htf_df: Optional[Any] = None, *, window: int = 200, max_hold: int = 50, cooldown_bars: int = 0, min_quality: float = 75.0, htf_tail: int = 250) -> CollectResult  # Tarixiy shamlar bo'ylab signal yig'ib, har birini R-natijaga aylantiradi.
    def split_chronological(trades: Sequence[Trade], first_frac: float = 0.5) -> Tuple[List[Trade], List[Trade]]  # Savdolarni signal vaqti bo'yicha saralab, ikki qismga bo'ladi.
    def summarize(trades: Sequence[Trade], cost_bps: float, n_future: int = 100, risk_pct: float = 1.0, seed: Optional[int] = None) -> Dict[str, Any]  # Savdolar yig'masi: turlar, yalpi kutilma va ``profit_probability.assess``.
    def verdict(all_report: Mapping[str, Any], first_report: Mapping[str, Any], second_report: Mapping[str, Any]) -> str  # Konservativ xulosa: ustunlik faqat barqaror va oraliq noldan yuqori bo'lsa.
    def build_report(results: Mapping[str, CollectResult], cost_bps: float, *, first_frac: float = 0.5, n_future: int = 100, risk_pct: float = 1.0, seed: Optional[int] = None, meta: Optional[Mapping[str, Any]] = None) -> str  # Instrumentlar bo'yicha yig'ilgan natijalardan o'qiladigan hisobot matni.
utils/chart_generator.py
    async def generate_chart_buffer(df: pd.DataFrame) -> bytes  # OHLCV DataFrame'dan xotirada candlestick chart yaratadi.
utils/chart_store.py — Monitoring oynasi uchun grafik (PNG) saqlash va SMC tahlil xulosasi.
    def charts_dir() -> str  # Grafiklar papkasi: <loyiha ildizi>/static/charts (cwd ga bog'liq emas).
    def sanitize_symbol(symbol: Any) -> str  # Simvolni fayl nomi uchun xavfsiz shaklga keltiradi ('EUR/USD' -> 'EUR_USD').
    def chart_filename(symbol: Any) -> str
    def is_chart_url(url: Any) -> bool  # Faqat bizning grafik manzilimiz (img.src ga xavfsiz qo'yish uchun).
    def save_chart(png_bytes: Any, symbol: Any, base_dir: Optional[str] = None) -> Optional[str]  # PNG ni saqlab, ``/static/charts/<nom>.png?v=<vaqt>`` manzilini qaytaradi.
    def clean_text(value: Any, limit: int = TEXT_LIMIT) -> str  # Matnni xavfsiz uzunlikka keltiradi va boshqaruv belgilarini olib tashlaydi.
    def fibo_zone(df: Any, lookback: int = 100) -> str  # Narx joylashgan Fibo zonasi (indikatordagi qoida bilan bir xil).
    def build_smc_summary(*, direction: Any, entry: Any, sl: Any, tp1: Any, tp2: Any = None, tp3: Any = None, quality: Any = None, reason: Any = "", session: Any = "", fibo_zone: Any = "", htf_trend: Any = "", ai_verdict: Any = "") -> Dict[str, Any]  # Dashboard uchun SMC xulosasi (JSON-xavfsiz: NaN/inf yo'q, matnlar cheklangan).
utils/checklist.py — Sessiya oldidan tekshiruv ro'yxati va AI uchun kitob qoidalari matni (sof funksiyalar).
    def due_reminder(now_utc: Optional[datetime], cfg: Optional[Dict], last_sent: Dict[str, str]) -> Optional[Tuple[str, str]]  # Hozir eslatma yuborish kerakmi? (zona, kun_kaliti) yoki None.
    def pre_session_text(zone: str) -> str  # Telegram (HTML) uchun sessiya oldidan tekshiruv ro'yxati.
    def ai_book_context(info: Dict) -> str  # AI baholash so'roviga qo'shiladigan kitob qoidalari va joriy holat (oddiy matn).
utils/dashboard.py
    def create_app(bot_state: dict, config: dict, lock)
utils/database.py
    class DatabaseManager
        def __init__(self, db_path=None)
        def add_mt5_trade(self, ticket: int, symbol: str, direction: str, entry: float, sl: float, tp1: float, tp2: float, volume: float, login=None, no_partial: bool = False)  # Kuzatuvga bitim qo'shadi. `login` berilmasa faol hisob raqami yoziladi.
        def get_active_mt5_trades(self, login=None) -> list  # Kuzatuvdagi bitimlar. `login` berilsa: shu hisobniki + hisobi noma'lum (0) qatorlar.
        def mark_mt5_tp1_done(self, ticket: int, login=None)  # TP1 bajarildi. `login` berilmasa shu ticket barcha hisoblarda belgilanadi (eski xatti-harakat).
        def delete_mt5_trade(self, ticket: int, login=None)  # Kuzatuvdan o'chiradi. `login` berilmasa shu ticket barcha hisoblardan o'chadi (eski xatti-harakat).
        def add_signal(self, time_str, symbol, direction, entry, sl, tp1, quality, reason, sig_hash=None)
        def get_pending_signals(self)
        def get_pending_signals_full(self) -> list  # PENDING signallar (dict): id, symbol, direction, entry, sl, tp1, ts (UTC epoch).
        def get_claimed_mt5_tickets(self) -> set  # Allaqachon signalga bog'langan MT5 pozitsiya ticketlari.
        def finalize_signal_from_mt5(self, sig_id, result: str, r_value: float, ticket: int) -> bool  # PENDING signalni MT5 dagi HAQIQIY natija bilan yopadi (bir marta).
        def update_signal_result(self, sig_id, result)
        def mark_signal_result(self, sig_hash: str, result: str) -> bool  # Sprint 2: TP/SL/Skip natijasini sig_hash orqali belgilash.
        def get_today_signals(self) -> list  # Bugungi UTC kun ichida yuborilgan barcha signallar.
        def delete_settings_by_prefix(self, prefix: str) -> int  # `prefix` bilan boshlanadigan sozlamalarni o'chiradi; o'chirilganlar sonini qaytaradi.
        def get_signal_journal(self, days: int = 30) -> list  # So'nggi `days` kundagi hamma signallar (eskidan yangiga), natijasi bilan.
        def get_period_pnl(self, days: int = 30) -> dict
        def add_history(self, time_str, symbol, is_buy, entry, result, r_gain)
        def get_history(self, limit=100)
        def add_chat_message(self, user_id, role, content, max_history=15)
        def get_chat_history(self, user_id, limit=15)
        def set_setting(self, key: str, value: str) -> None
        def get_setting(self, key: str, default: str = "") -> str
        def register_or_update_user(self, user_id: str, username: str = None, first_name: str = None, last_name: str = None, default_status: str = "ACTIVE") -> None
        def get_user_status(self, user_id: str)
        def update_user_status(self, user_id: str, status: str) -> None
        def get_all_users(self) -> list
        def get_stats(self, hours=None, limit=100)
        def clear_all_stats(self)
        def has_active_subscription(self, user_id: str) -> bool
        def activate_subscription(self, user_id: str, plan_name: str, plan_days: int) -> str
        def create_sub_payment(self, user_id: str, username: str, first_name: str, plan_code: str, plan_name: str, plan_days: int, price: str, photo_file_id: str) -> int
        def get_sub_payment(self, pay_id: int)
        def update_sub_payment_status(self, pay_id: int, status: str) -> None
        def delete_user(self, user_id: str) -> None
        def delete_all_users(self, exclude_ids: list = None) -> int
utils/discipline.py — Intizom qoidalari (sof funksiyalar; bazaga/tarmoqqa bog'liq emas).
    def count_losses(rows) -> int  # Natijasi zarar bo'lgan signallar soni. Ro'yxat bo'lmasa yoki buzuq qator: e'tiborsiz.
    def daily_lock_verdict(rows, cfg: Optional[Dict] = None) -> Tuple[bool, int, str]  # (to'xtatilgan, bugungi zararlar soni, izoh). Limit 0 bo'lsa qoida o'chiq.
    def currency_exposure(symbol: str, direction: str) -> Dict[str, int]  # Sof valyuta ekspozitsiyasi: BUY EUR/USD = {EUR: +1, USD: -1}. Kripto = bitta 'CRYPTO' omili.
    def find_correlated(symbol: str, direction: str, open_list: Iterable[Tuple[str, str]]) -> Optional[Dict]  # Yangi savdo bilan BIR TOMONLAMA umumiy valyuta ekspozitsiyasi bor ochiq savdo (yoki None).
    def open_exposures(pending_rows, mt5_positions, window_hours: float = DEFAULT_WINDOW_HOURS, now: Optional[datetime] = None) -> List[Tuple[str, str]]  # Ochiq deb hisoblanadigan (simvol, yo'nalish) lar.
    def correlation_window_hours(cfg: Optional[Dict]) -> float
    def correlation_verdict(symbol: str, direction: str, open_list: Iterable[Tuple[str, str]], cfg: Optional[Dict] = None) -> Tuple[bool, str]  # (ruxsat, izoh). 'off': doim (True, ''). 'warn': ruxsat + izoh. 'block' (sukut): rad.
utils/exchange.py — ExchangeClient — yfinance Backend (AWS EC2 Uchun Optimallashtirilgan)
    def period_for(timeframe: str, bars_needed: int) -> str  # Soatlik timeframe uchun kerakli shamlarga yetadigan eng kichik davr (PERIOD_DAYS gacha).
    def next_period(timeframe: str, current: str) -> Optional[str]  # Davr yetmasa, keyingi kattaroq qadam (PERIOD_DAYS gacha); chegarada None.
    def drop_unclosed(df: Optional[pd.DataFrame], timeframe: str, now) -> Optional[pd.DataFrame]  # Hali yopilmagan (shakllanayotgan) oxirgi shamni olib tashlaydi.
    class ExchangeClient  # yfinance asosida bozor ma'lumotlarini oluvchi klass.
        def __init__(self, config: dict)
        async def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int = 300, closed_only: bool = False) -> Optional[pd.DataFrame]  # OHLCV ma'lumotlarini yfinance orqali olish.
        def get_balance(self)  # Hisob balansi (sim. demo uchun).
        def create_order(self, *args, **kwargs)  # Order yaratish (sim. demo uchun).
utils/genetic_code.py — GENETIK_KOD.md ning avtomatik bloklarini koddan chiqaradi (sof funksiyalar, tarmoqsiz).
    class ModuleInfo  # Bitta .py faylning qisqacha tavsifi.
    def list_python_files(root) -> List[str]  # Indekslanadigan .py fayllar (nisbiy, `/` bilan, tartiblangan).
    def describe_module(path: str, source: str, include_private_methods: bool = False) -> ModuleInfo  # Modul sarlavhasi (docstring 1-qatori) va ochiq funksiya/klass/metodlari.
    def extract_tables(source: str) -> List[Tuple[str, str]]  # `CREATE TABLE IF NOT EXISTS` bloklari: [(jadval, ustunlar matni)] (uchrash tartibida).
    def extract_added_columns(source: str) -> List[Tuple[str, str]]  # Literal `ALTER TABLE x ADD COLUMN ...` migratsiyalari: [(jadval, ustun tavsifi)].
    def extract_callbacks(source: str) -> List[str]  # Inline tugma `callback_data` prefikslari va ularni qabul qiluvchi tekshiruvlar (tartiblangan).
    def extract_menu_buttons(source: str) -> List[str]  # Doimiy (f-string bo'lmagan) tugma yozuvlari (tartiblangan, takrorsiz).
    def extract_db_settings(source: str) -> List[Tuple[str, str]]  # Bazadagi sozlamani o'qish chaqiruvlari: [(kalit, sukut)] (tartiblangan, takrorsiz).
    def extract_env_vars(source: str) -> List[str]  # Muhit o'zgaruvchilari nomlari (getenv va environ.get chaqiruvlaridagi literal nomlar).
    def extract_cfg_keys(source: str) -> Dict[str, Set[str]]  # settings.yaml bo'limlari bo'yicha kodda o'qiladigan kalitlar (regex; to'liq bo'lmasligi mumkin).
    def render_all(root) -> Dict[str, str]  # Hamma AUTO blok matnlari: {blok_nomi: matn}.
    def apply_blocks(doc: str, blocks: Dict[str, str]) -> str  # AUTO belgilari orasidagi matnni almashtiradi. Belgisi yo'q blok uchun KeyError.
    def stale_blocks(doc: str, blocks: Dict[str, str]) -> List[str]  # Hujjatdagi matni koddan chiqarilganidan farq qiladigan (yoki belgisi yo'q) bloklar nomlari.
utils/install_check.py — O'rnatilgan fayllar to'plamini tekshirish ("bot ishlamadi" sababini topish).
    class Problem  # Bitta topilma: daraja, nima bo'lgani va qanday tuzatish.
    def redact(text: str) -> str  # Telegram bot tokeniga o'xshash qismlarni yashiradi.
    def find_missing_files(root: Path) -> list[Problem]
    def find_stale_files(root: Path) -> list[Problem]
    def find_import_problem(root: Path, module: str = "bot", timeout: int = 120) -> Optional[Problem]  # `import <module>` ni alohida jarayonda sinaydi; xato qatorini beradi.
    def find_missing_packages(finder: Callable[[str], object] = importlib.util.find_spec) -> list[Problem]
    def find_env_problems(root: Path, environ: Optional[Mapping[str, str]] = None) -> list[Problem]
    def find_launcher_problems(root: Path) -> list[Problem]
    def run_checks(root: Path, skip_imports: bool = False, skip_packages: bool = False) -> list[Problem]
    def render_report(problems: list[Problem]) -> str
    def main(argv: list[str], root: Optional[Path] = None) -> int
utils/journal.py — Savdo jurnali: signallar tarixini CSV ga chiqarish va qisqa xulosa (sof funksiyalar).
    def build_rows(entries: Iterable, cfg: Dict) -> List[Dict]  # ``db.get_signal_journal()`` yozuvlaridan CSV qatorlari. Lug'at bo'lmagan yozuv tashlanadi.
    def summarize(rows: List[Dict]) -> Dict  # Qisqa xulosa: jami, yutuq/zarar, winrate, R yig'indisi va killzone ichi/tashqarisi.
    def export_csv(path: str, rows: List[Dict]) -> str  # CSV (UTF-8 BOM: Excel to'g'ri ochadi). Ustunlar sarlavhasi qator bo'lmasa ham yoziladi.
    def main(argv: Sequence[str], db, cfg: Optional[Dict] = None, out: Callable[[str], None] = print) -> int  # ``python scripts/export_journal.py [--days 30] [--out logs/journal_YYYYMMDD.csv]``.
utils/kb_check.py — Bilim bazasi qamrovi: kitob talablari kalit so'zlari ``bilim_bazasi/`` da bormi.
    def check_kb(folder: str) -> Optional[List[Dict]]  # Har talab uchun {id, name, source, found, files, ok}. Papka yo'q bo'lsa None.
    def main(argv: Sequence[str], out: Callable[[str], None] = print) -> int
utils/launcher_path.py — Mijoz ilovasi (mj_trading_client.py) uchun bot ishga tushirgichini (bat) topish.
    def search_dirs(app_dir: str, cwd: Optional[str] = None) -> List[str]  # Qidiriladigan papkalar tartibi: ilova papkasi, joriy papka, ularning 2 daraja ota-papkalari.
    def find_launcher(dirs: Iterable[str], names: Iterable[str] = LAUNCHER_NAMES) -> Optional[str]  # Birinchi mavjud ishga tushirgich yo'li (papka tartibi ustun, keyin nom tartibi).
    def not_found_message(dirs: Iterable[str], names: Iterable[str] = LAUNCHER_NAMES) -> str  # Topilmaganda foydalanuvchiga nima qidirilgani va qayerdan aytiladigan matn.
utils/lot_sizing.py — Risk asosida lot hisoblash va risk tekshiruvi (sof funksiyalar).
    def floor_to_step(value: float, step: float) -> float  # value ni step ning karraligiga PASTGA yaxlitlaydi (hech qachon yuqoriga emas).
    def risk_per_lot(sl_distance: float, tick_size: float, tick_value: float) -> float  # 1.00 lot SL ga yetganda hisob valyutasidagi zarar.
    def lot_for_risk(equity: float, risk_pct: float, sl_distance: float, tick_size: float, tick_value: float, vol_min: float, vol_max: float, vol_step: float) -> Tuple[Optional[float], str]  # Kapitalning risk_pct foiziga mos lot. (lot, sabab) qaytaradi.
    def risk_check(volume: float, equity: float, sl_distance: float, tick_size: float, tick_value: float, max_risk_pct: float) -> Tuple[bool, float, float, str]  # Berilgan hajm shu hisob uchun ruxsat etilgan riskdan oshmasligini tekshiradi.
utils/mt5_client.py
    def history_window_end(now: datetime) -> datetime  # `history_deals_get` uchun `date_to`: hozirdan 1 kun keyin.
    class MT5Client  # MetaTrader 5 bilan ishlash uchun yagona mijoz (ulanish, lot, savdo, BU, panic).
        def __init__(self, db)
        def _init_accounts_table(self)
        def is_available(self) -> bool
        def _saved_creds(self) -> Tuple[Optional[int], str, str]
        def connect(self, login: int, password: str, server: str, save: bool = True, terminal_path: str = "") -> Tuple[bool, str]
        def ensure_connected(self) -> Tuple[bool, str]
        def disconnect(self) -> None
        def get_account_info(self) -> Dict
        def resolve_symbol(self, sym: str) -> Optional[str]
        def check_spread_ex(self, mt5_sym: str, sl_distance: Optional[float] = None) -> "spread_guard.SpreadVerdict"  # Spreadni instrument turiga mos tekshiradi (forex/oltin: pip; kripto/indeks:
        def check_spread(self, mt5_sym: str) -> Tuple[bool, float, float]  # Eski imzo: (ok, qiymat, limit). Qiymat forex/oltinda pip, boshqalarda foiz.
        def check_daily_drawdown(self) -> Tuple[bool, str, Dict]
        def drain_alerts(self) -> List[str]  # Adminga yuborilishi kerak bo'lgan ogohlantirishlarni olib, navbatni bo'shatadi.
        def _alert_once(self, kind: str, login, period: str, text: str) -> None  # Ogohlantirishni bir davr (kun yoki hafta) uchun BIR marta yuboradi / navbatga qo'yadi.
        def set_kill_switch_notifier(self, fn) -> None  # Kill-switch matni darrov yuboriladigan funksiya: ``fn(matn)`` (v27.6).
        def _emit_alert(self, text: str) -> None  # Matnni bildirgichga beradi; yetkazilmasa navbatga qo'yadi (matn hech qachon yo'qolmaydi).
        def _notify_kill_switch(self, kind: str, msg: str) -> None  # Kill-switch ogohlantirishini kun (haftalik uchun hafta) davomida BIR marta yuboradi (v27.6).
        @staticmethod def _kill_alert(title: str, reason: str, login, footer: str) -> str
        def risk_snapshot(self) -> Dict  # Dashboard uchun: kunlik / haftalik / umumiy drawdown holati va kill-switch.
        def check_weekly_drawdown(self) -> Tuple[bool, str, Dict]  # Dushanbadan (00:00 UTC) beri yopiq + ochiq zarar haftalik limitdan oshmaganini tekshiradi.
        def check_total_drawdown(self) -> Tuple[bool, str, Dict]  # Pik equity dan umumiy drawdown kill-switch (har hisob uchun alohida).
        @staticmethod def _step_decimals(step: float) -> int  # Hajm qadamining kasr xonalari soni (0.001 -> 3, 0.01 -> 2, 1 -> 0).
        @staticmethod def split_volume_for_targets(volume, targets, vol_min, vol_step) -> List[tuple]  # Hajmni TP darajalari bo'yicha leglarga bo'ladi: [(yorliq, narx, hajm), ...].
        @staticmethod def _tick_params(info) -> Tuple[float, float]  # (tick_size, 1 tick zarar qiymati). Zarar uchun tick_value_loss afzal.
        def calculate_lot_ex(self, sym: str, entry: float, sl: float, risk_perc: float) -> Tuple[Optional[float], str]  # Risk foiziga mos lot va sabab. Lot None bo'lsa, savdo ochilmasin.
        def calculate_lot(self, sym: str, entry: float, sl: float, risk_perc: float) -> Optional[float]  # Lot pastga yaxlitlanadi; minimal lot ham riskka sig'masa None.
        def _filling_mode(self, info) -> int
        @classmethod def _position_items(cls, positions) -> List[Dict]  # Ochiq pozitsiyalarni risk_guard kutadigan lug'atlarga aylantiradi.
        def open_trade(self, sym: str, direction: str, lot: Optional[float], sl: float, tp: float, comment: str = "Titan V27.2", risk_perc: Optional[float] = None, dollar_basis_vol: Optional[float] = None) -> Dict  # Savdo ochadi.
        def get_open_positions(self) -> List[Dict]
        def close_position(self, ticket: int, volume: Optional[float] = None) -> Tuple[bool, str]
        def modify_sl_tp(self, ticket: int, sl: Optional[float] = None, tp: Optional[float] = None) -> Tuple[bool, str]
        def move_to_breakeven(self, ticket: int) -> Tuple[bool, str]
        def panic_close_all(self) -> Dict
        def connected_login(self) -> Optional[int]  # Hozir MT5 ga ulangan hisob raqami; ulanmagan yoki noma'lum bo'lsa None.
        def _breakeven_split_leg(self, tr, p, tp1: float, entry: float, is_buy: bool) -> Optional[str]  # TP-split leg (TP2/TP3): TP1 ga yetganda qisman yopilmaydi, faqat SL -> kirish.
        def process_breakeven_and_partial(self) -> List[str]  # Ulangan hisobning kuzatuvdagi bitimlari uchun Auto-BU va TP1 da 50% yopish.
        def get_positions_by_magic(self, magic: int) -> list
        def close_positions_by_magic(self, magic: int) -> tuple
        def get_deals_summary_by_magic(self, magic: int, days: int = 7) -> dict
        def get_closed_positions(self, days: int = 4) -> Optional[list]  # So'nggi `days` kunda TO'LIQ yopilgan pozitsiyalar (signal_reconcile.ClosedPosition).
        def get_server_utc_offset(self, symbol: str) -> Optional[int]  # Broker server vaqtining UTC dan farqi (soniya) yoki None (aniqlab bo'lmadi).
        def list_accounts(self) -> List[Dict]
        def get_account_record(self, acc_id: int) -> Optional[Dict]
        def get_active_account_record(self) -> Optional[Dict]
        def add_or_update_account(self, login: int, password: str, server: str, terminal_path: str = "", label: str = "", set_active: bool = True, auto_copy: bool = True) -> int
        def delete_account(self, acc_id: int) -> Tuple[bool, str]
        def toggle_auto_copy(self, acc_id: int) -> Tuple[bool, int]
        def set_terminal_path(self, acc_id: int, path: str) -> Tuple[bool, str]
        def connect_account(self, acc_id: int, set_active: bool = True) -> Tuple[bool, str]
        def restore_active_account(self) -> None
        def get_account_analytics(self, acc_id: Optional[int] = None, days: int = 30, restore_active: bool = True) -> Dict  # Tanlangan hisob bo'yicha to'liq professional trader statistikasi, margin va ochiq bitimlarni qaytaradi.
        def get_all_accounts_summary(self) -> Dict  # Barcha saqlangan hisoblar bo'yicha umumiy balans, equity, P&L va bitimlar sonini yig'adi.
        def duplicate_position_note(self, sym: str, direction: str) -> str  # Ulangan hisobda bir juftlik + bir yo'nalishda ochiq pozitsiya limitiga
        def account_session(self, acc_id: int) -> Iterator[Tuple[bool, str]]  # Bitta hisobga vaqtincha o'tadi, ish tugagach faol hisobga qaytaradi.
        def _open_checked(self, symbol, direction, lot, sl, tp, comment, risk_perc, check_duplicates) -> Dict  # Ulangan hisobda (ixtiyoriy takroriy tekshiruvdan so'ng) savdo ochadi.
        def _dollar_basis_active(self) -> bool  # `$-SL` yoki `$-TP` yoqilganmi (split legda butun hajm asos bo'ladi).
        def _split_on_current_account(self, symbol, direction, lot, sl, targets, comment, risk_perc, check_duplicates) -> List[Dict]  # Ulangan hisobda signalni TP1/TP2/TP3 leglariga bo'lib ochadi.
        def open_trade_split_all_accounts(self, symbol: str, direction: str, lot: Optional[float], sl: float, targets: List[tuple], comment: str = "Titan Multi", risk_perc: Optional[float] = None, check_duplicates: bool = False) -> List[Dict]  # Auto-Copy yoqilgan barcha hisoblarda signalni TP1/TP2/TP3 leglariga bo'lib ochadi.
        def open_trade_all_accounts(self, symbol: str, direction: str, lot: Optional[float], sl: float, tp: float, comment: str = "Titan Multi", risk_perc: Optional[float] = None, check_duplicates: bool = False) -> List[Dict]  # Auto-Copy yoqilgan barcha hisoblarda savdo ochadi (hisoblar KETMA-KET).
utils/mt5_signal.py — GEMINI V20 BOT - MetaTrader 5 Signal Yuborish Moduli
    class MT5SignalSender  # MetaTrader 5 orqali signal yuborish
        def __init__(self, config: dict)
        def calculate_lot(self, symbol: str, risk_perc: float, entry: float, sl: float) -> float  # Balans va riskdan kelib chiqib lotni hisoblash
        def send_signal(self, symbol: str, direction: str, entry: float, sl: float, tp1: float, tp2: float, tp3: float, volume: float = None, comment: str = "GEMINI V27") -> bool  # MT5 Signal yuborish (Smarter V27)
        def close_all_positions(self) -> dict  # Barcha ochiq pozitsiyalarni yopish (Panic Button)
        def get_terminal_summary(self) -> dict  # Terminal holati summarysi - V27 Enhanced
        def close(self)
utils/mt5_stats.py — MT5 deal tarixidan statistika (sof funksiyalar, MetaTrader5 ga bog'liq emas).
    def deal_pnl(d) -> float  # Bitta savdo dealining sof natijasi (profit + swap + komissiya + fee).
    def realized_pnl(deals: Iterable, since: Optional[float] = None) -> float  # Realizatsiya qilingan sof P&L (pul bo'yicha). Depozit/yechish kirmaydi.
    def balance_transfers(deals: Iterable) -> List[Event]  # Depozit (+) va yechib olish (-) hodisalari.
    def balance_events(deals: Iterable) -> List[Event]  # Balansni o'zgartirgan barcha hodisalar, vaqt bo'yicha tartiblangan.
    def closed_trades(deals: Iterable, open_position_ids: Iterable[int] = ()) -> List[ClosedTrade]  # Deallarni pozitsiya bo'yicha guruhlab, to'liq yopilgan bitimlarni beradi.
    def compute_stats(trades: Sequence[ClosedTrade]) -> Dict  # Win-Rate, Profit Factor, o'rtacha yutuq/zarar, seriyalar.
    def window_start_balance(balance_now: float, events: Iterable[Event]) -> float  # Davr boshidagi balans: hozirgi balans - davr ichidagi barcha o'zgarishlar.
    def max_drawdown(events: Sequence[Event], start_balance: float, final_equity: Optional[float] = None) -> Tuple[float, float]  # Balans egri chizig'idagi maksimal pasayish: (USD, cho'qqiga nisbatan %).
    def daily_pnl_pct(balance: float, realized_today: float, floating: float) -> Tuple[float, float, float]  # Kunlik natija: (jami $, baza $, imzoli %).
utils/news.py
    def symbol_currencies(symbol) -> set  # Instrumentga ta'sir qiladigan valyutalar: 'EUR/USD' -> {EUR, USD}.
    class NewsWatcher
        def __init__(self, config)
        async def fetch_news(self)
        async def blocking_events(self, symbol, now=None, before_min=None, after_min=None)  # Shu instrumentga hozir ta'sir qiladigan yuqori ta'sirli yangiliklar.
        async def check_upcoming_news(self)
        @staticmethod def format_news_alert(news: dict) -> str
utils/ocr_fallback.py — Skanerlangan (rasm) PDF lar uchun OCR zaxirasi.
    def validate_langs(langs: str) -> str  # tesseract til kodlari ('eng+tur'). Buyruqqa tushadi: qat'iy tekshiriladi.
    def file_sha1(path: str) -> str
    def clean_ocr_text(raw: Optional[str]) -> str  # OCR shovqinini (chizma belgilari, o'q raqamlari) olib tashlaydi.
    def needs_ocr(page_texts: List[str]) -> bool  # Sahifalarning kamida 30% i matnsiz bo'lsa, hujjat skanerlangan hisoblanadi.
    def sidecar_path(pdf_path: str) -> str
    def is_sidecar_of_existing_pdf(path: str) -> bool  # `x_OCR.txt` va yonida `x.pdf` bor bo'lsa True: PDF keshi.
    def write_sidecar(pdf_path: str, text: str, langs: str, dpi: int) -> None
    def read_sidecar(pdf_path: str) -> Optional[str]  # Kesh matni; fayl yo'q, sarlavha buzuq yoki PDF o'zgargan bo'lsa None.
    def ocr_available() -> bool
    def ocr_page(pdf_path: str, page_no: int, langs: str, dpi: int, timeout: int = 90) -> str  # Bitta sahifani rasmga aylantirib o'qiydi (argument ro'yxati, shell yo'q).
    def extract_with_ocr(pdf_path: str, page_texts: List[str], langs: Optional[str] = None, dpi: Optional[int] = None, max_pages: Optional[int] = None, progress: Optional[Callable[[int, int], None]] = None) -> str  # Matnsiz sahifalarni OCR qiladi, matnli sahifalarni o'zgartirmay saqlaydi.
utils/optimizer_guard.py — Genetik optimizator taklifini xavfsiz qo'llash.
    class Decision
    def decide_min_quality(current: float, suggested: float, history_len: int, autoapply: bool, min_history: int = 30, max_step: float = 3.0, floor: float = 60.0, ceiling: float = 95.0, min_change: float = 1.0) -> Decision
    def update_yaml_key(path: str, keys: Sequence[str], value) -> None  # YAML faylda faqat bitta kalitni yangilaydi (qolganlari saqlanadi), atomik.
utils/outcome.py — Signal natijasi sham high/low bo'yicha (virtual monitor uchun).
    def bars_since(df: Optional[pd.DataFrame], signal_time) -> Optional[pd.DataFrame]  # Signal vaqtidan KEYIN (yoki aynan o'sha daqiqada) ochilgan shamlar.
    def evaluate_outcome(side: str, sl: float, tp1: float, df: Optional[pd.DataFrame]) -> Optional[str]  # Birinchi tegilgan daraja bo'yicha natija: 'WIN (TP1)', 'LOSS (SL)' yoki None.
    def resolve_exit(side: str, sl: float, tp1: float, df: Optional[pd.DataFrame]) -> Optional[Tuple[str, float]]  # Soya jurnali uchun natija: ('WIN', tp1) | ('LOSS', sl) | None (hali hal bo'lmagan).
    def bars_needed(signal_time, now=None, bar_minutes: int = 15, lo: int = 4, hi: int = 500) -> int  # Signal yoshiga yetadigan sham soni (so'rov `limit` i). Vaqt yo'q bo'lsa: 2.
utils/persistence.py — utils/persistence.py — Kengaytirilgan holat saqlash
    def load_state()  # bot_state ni yuklash.
    def save_state(state)  # bot_state ni saqlash.
    def save_extras(price_alerts: dict, dedup_cache: dict, onboarding_done: set)  # Deploy tayyorligi: Restart'dan omon qaladigan qo'shimcha holatlar.
    def load_extras() -> dict  # Extras holatni yuklash.
utils/position_sizer.py — GEMINI SMC TITAN V27.2 — Position Sizer
    def pip_value_per_lot(spec: dict, entry: float) -> float  # 1 lot uchun 1 pip qiymati ($).
    def calculate_position(balance: float, risk_pct: float, entry: float, sl: float, symbol: str) -> dict  # Kapital va SL asosida optimal pozitsiya hajmini hisoblash.
    def format_position_line(balance: float, risk_pct: float, entry: float, sl: float, tp1: float, tp2: float, symbol: str) -> str  # Signal xabariga qo'shish uchun tayyor qator.
utils/price_fetcher.py
    def get_current_price(symbol: str) -> str  # Belgilangan instrument (masalan: XAUUSD, BTCUSDT, GOLD) uchun real vaqt rejimida narxni oladi.
utils/profit_probability.py — Foyda ehtimoli: formulalar, bootstrap va Monte-Karlo (sof funksiyalar).
    def breakeven_win_rate(win_r: float, loss_r: float = 1.0) -> float  # Zararsizlik win-rate: shu darajada kutilma 0 (xarajatsiz). L / (W + L).
    def expectancy_r(p: float, win_r: float, loss_r: float = 1.0, cost_r: float = 0.0) -> float  # Bitta savdoning kutilgan natijasi (R): p*W - (1-p)*L - xarajat.
    def wilson_interval(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]  # Win-rate uchun Wilson ishonch oralig'i (standart 95%). n=0 -> (0, 1).
    def prob_profit(n: int, p: float, win_r: float, loss_r: float = 1.0, cost_r: float = 0.0) -> float  # n ta savdodan keyin jami natija > 0 bo'lish ehtimoli (aniq binomial yig'indi).
    def bootstrap_summary(values: Optional[Sequence[Any]], iterations: int = 2000, seed: Optional[int] = None) -> Dict[str, Any]  # R natijalaridan qayta tanlab o'rtacha (kutilma) taqsimotini baholaydi.
    def simulate_equity(r_values: Optional[Sequence[Any]], n_trades: int, risk_pct: float, trials: int = 2000, seed: Optional[int] = None, dd_limit_pct: float = 12.0) -> Dict[str, Any]  # Kelajakdagi ``n_trades`` ta savdoni Monte-Karlo bilan simulyatsiya qiladi.
    def assess(r_values: Optional[Sequence[Any]], n_future: int = 100, risk_pct: float = 1.0, seed: Optional[int] = None, iterations: int = 2000, trials: int = 2000, dd_limit_pct: float = 12.0, cost_r: float = 0.0) -> Dict[str, Any]  # Yopilgan savdolar R ro'yxatidan to'liq hisobot (lug'at).
    def format_text(report: Dict[str, Any]) -> str  # ``assess`` natijasini o'qiladigan matnga aylantiradi (halol cheklovlar bilan).
    def scenario_table(rr: float = 1.5, win_rates: Sequence[float] = DEFAULT_WIN_RATES, n_trades: Sequence[int] = DEFAULT_HORIZONS, loss_r: float = 1.0, cost_r: float = 0.0) -> List[Dict[str, Any]]  # Win-rate bo'yicha: kutilma (R) va n ta savdodan keyin foyda ehtimoli.
    def format_scenario_text(table: List[Dict[str, Any]], rr: float) -> str  # Stsenariy jadvalini matn (jadval) ko'rinishida chiqaradi.
utils/psychology_guard.py — Psixologiya va FOMO himoyasi (Marcos Leitao 13-bob + Simple Trading Book), v27.5 dan.
    def check_trading_psychology(loss_streak: int = 0, daily_trades: int = 0, max_consecutive_losses: int = 2, max_daily_trades: int = 6, chasing_atr: float = 0.0, max_chase_atr: float = 1.5) -> Tuple[bool, str]  # Savdoga kirishdan oldin psixologik va intizom tekshiruvi: (ruxsat, sabab).
    def chasing_atr(direction: str, price: float, levels: Optional[Dict[str, float]], atr: float) -> float  # Narx Fibo kirish zonasidan qancha ATR uzoqlashgani (zona ichida/orqasida 0.0).
    def loss_streak_from_rows(rows: Any, now: datetime, window_hours: float = 12.0) -> int  # Oxirgi yopilgan signallardan ketma-ket zararlar soni (vaqt bo'yicha cheklangan).
    def daily_trade_count(rows: Any) -> int  # Bugungi signallar soni (SKIP hisobga kirmaydi; PENDING kiradi).
    def psychology_settings(cfg: Optional[Dict]) -> Dict[str, Any]  # ``risk.psychology`` ni tekshirilgan lug'atga aylantiradi (buzuq -> standart).
    def psychology_verdict(settings: Dict[str, Any], streak: int, daily_trades: int, chasing: float) -> Tuple[str, str, str]  # (holat, izoh, qisqa_belgi): holat = off | ok | warn | block.
utils/rag_engine.py
    class RAGEngine
        def __init__(self, api_keys=None, k_base_dir="bilim_bazasi", index_file="vector_db/index.json")
        def setup_client(self)  # SDK Clientni joriy kalit bilan sozlash
        def load_index(self)  # Lokal fayldan vektorlarni va matnlarni yuklash
        def save_index(self)  # Vektorlarni diskka saqlash
        def chunk_text(self, text, chunk_size=1200, overlap=300)  # Uzun matnni ma'noli bo'laklarga ajratish (100% qamrov uchun overlap oshirildi)
        def extract_text_advanced(self, file_path)  # Fayldan matnni 100% aniqlikda chiqarish (PDF, Word, Excel, JSON, CSV, TXT)
        async def build_index(self, force=False)  # Barcha kitoblarni o'qib, yangi index yig'ish
        def search(self, query, top_k=8)  # Vektorli qidiruv va fayllar ro'yxati nazorati (Fix 404)
        def get_kb_stats(self)  # AWS va lokal uchun statistika
utils/requirements_sync.py — requirements.txt ni o'rnatilgan kutubxonalar versiyalari bilan to'ldirish.
    class ScanResult  # Loyiha skanerining natijasi.
    class Resolution  # Import nomlarini o'rnatilgan paketlarga moslash natijasi.
    class Change  # Bitta qator o'zgarishi. ``old=None``: avval versiya ko'rsatilmagan/yo'q edi.
    class MergeResult  # requirements matnini yangilash natijasi.
    class Environment  # Skanerga kerak bo'lgan Python muhiti ma'lumotlari (testda almashtiriladi).
    def normalize_name(name: str) -> str  # PEP 503 bo'yicha: ``Python_Dotenv`` -> ``python-dotenv``.
    def scan_project(root: Path) -> ScanResult  # ``root`` ichidagi barcha ``.py`` fayllardagi importlarni yig'adi.
    def third_party_modules(scan: ScanResult, stdlib: Collection[str]) -> list[str]  # Standart kutubxona va loyihaning o'z modullarini chiqarib tashlaydi.
    def resolve_pins(modules: Iterable[str], dist_map: Mapping[str, Sequence[str]], version_of: Callable[[str], str]) -> Resolution  # Import nomlarini o'rnatilgan paket versiyalariga aylantiradi.
    def merge_requirements(text: str, pins: Mapping[str, str]) -> MergeResult  # Mavjud paketlarni ``pins`` ga o'tkazadi, yetishmaganini oxiriga qo'shadi.
    def real_environment() -> Environment  # Joriy muhit: standart kutubxona nomlari, import->paket xaritasi, versiyalar.
    def main(argv: Sequence[str], root: Optional[Path] = None, out: Callable[[str], None] = print, environment: Optional[Environment] = None) -> int  # CLI kirish nuqtasi. Chiqish kodi: 0 = muvaffaqiyat, 2 = muhit mos emas.
utils/risk_guard.py — Risk himoyasi: kunlik zarar byudjeti va umumiy ochiq risk (sof funksiyalar).
    def parse_pct(raw, default: float) -> float  # Sozlama qiymatini foizga aylantiradi. Noto'g'ri/manfiy qiymat: default.
    def position_risk_usd(side: str, volume: float, entry: float, sl: float, tick_size: float, tick_value: float) -> Optional[float]  # Pozitsiya SL ga yetsa kirish narxiga nisbatan zarar ($).
    def open_risk_total(positions: Iterable[Mapping], unknown_usd: float) -> float  # Ochiq pozitsiyalarning jami riski ($). Noma'lum riskli pozitsiya
    def total_risk_check(open_usd: float, new_usd: float, equity: float, max_pct: float) -> Tuple[bool, float, str]  # (ruxsat, jami risk %, sabab). max_pct <= 0 bo'lsa tekshiruv o'chiq.
    def day_budget_check(day_pnl_usd: float, base: float, limit_pct: float, new_risk_usd: float) -> Tuple[bool, float, str]  # (ruxsat, qolgan byudjet $, sabab).
    def week_budget_check(week_pnl_usd: float, base: float, limit_pct: float, new_risk_usd: float) -> Tuple[bool, float, str]  # (ruxsat, qolgan byudjet $, sabab): haftalik zarar byudjeti, savdo OLDIDAN.
    def week_start_utc(now: datetime) -> datetime  # Joriy haftaning boshi: dushanba 00:00 UTC. Naive vaqt UTC deb olinadi.
    def weekly_loss_status(closed_pnl_usd: float, floating_pnl_usd: float, base_usd: float, limit_pct: float) -> Tuple[bool, float, str]  # (ruxsat, haftalik zarar %, sabab): MT5Client ning haftalik kill-switch tekshiruvi.
    def total_drawdown_status(equity: float, peak_equity, limit_pct: float) -> Tuple[bool, float, float, str]  # (ruxsat, drawdown %, yangi pik equity, sabab): MT5Client ning umumiy DD tekshiruvi.
    def weekly_loss_check(week_pnl_usd: float, week_base: float, limit_pct: float, new_risk_usd: float = 0.0) -> Tuple[bool, float, str]  # (ruxsat, qolgan byudjet $, sabab): haftalik zarar limiti (v27.6 shartnomasi).
    def total_drawdown_check(peak_equity: float, current_equity: float, limit_pct: float) -> Tuple[bool, float, str]  # (ruxsat, drawdown %, sabab): pik kapitalga nisbatan umumiy drawdown (v27.6).
utils/risk_policy.py — Risk siyosati (sof funksiyalar): kitob "bitta savdoga 1% (kamdan-kam 1.5%), maksimum 2%" deydi.
    def risk_policy(cfg: Dict) -> Tuple[float, List[str]]  # (samarali risk %, izohlar). Qat'iy chegara ``risk.max_risk_pct`` berilgan bo'lsa qo'llanadi.
    def apply_risk_policy(cfg: Dict) -> List[str]  # Qat'iy chegara qiymatni o'zgartirgan bo'lsa ``trend.risk_perc`` ni yangilaydi; izohlarni qaytaradi.
utils/risk_settings.py — MT5 risk sozlamalarini ko'rish va o'zgartirish (sof mantiq, DB ga get/set orqali).
    def reset_kill_switch(db) -> int  # Umumiy drawdown kill-switch ni o'chiradi va pik equity ni qayta boshlaydi.
    def get_all(db) -> Dict[str, str]
    def set_value(db, alias: str, raw) -> Tuple[bool, str]  # Qiymatni tekshirib saqlaydi. (ok, xabar). Qisqa nom (``max_pos``) ham qabul qilinadi.
    def render(db) -> str
    def main(argv, db) -> int  # argv: [] -> ko'rsatadi; [nom, qiymat] -> o'zgartiradi. Chiqish kodi.
utils/robot_manager.py
    class RobotManager  # .ex5 / .mq5 (MT5 Expert Advisor) va .py savdo robotlarini yuklash,
        def __init__(self, db, robots_dir: str = "robots", logs_dir: str = "logs/robots")
        def save_python_robot(self, file_bytes: bytes, filename: str, symbol: str = "XAU/USD", timeframe: str = "15m", max_lot: float = 0.20) -> Tuple[bool, str]
        def save_mt5_ea(self, file_bytes: bytes, filename: str, symbol: str = "XAU/USD", timeframe: str = "15m", max_lot: float = 0.20) -> Tuple[bool, str]
        def start_python_robot(self, robot_id: int) -> Tuple[bool, str]
        def stop_python_robot(self, robot_id: int) -> Tuple[bool, str]
        def list_robots(self) -> List[Dict]
        def get_robot_logs(self, robot_id: int, lines: int = 25) -> str
        def get_robot(self, robot_id: int) -> Optional[Dict]
        def toggle_ea_status(self, robot_id: int) -> Tuple[bool, str]
        def delete_robot(self, robot_id: int) -> Tuple[bool, str]
utils/sessions.py — Sessiya / killzone filtri (sof funksiyalar, tarmoq va bazaga bog'liq emas).
    def classify_session(now_utc: Optional[datetime], cfg: Optional[Dict] = None) -> Dict  # Berilgan paytning sessiya zonasini aniqlaydi.
    def killzone_age_minutes(now_utc: Optional[datetime], cfg: Optional[Dict] = None) -> Optional[Tuple[str, int, datetime]]  # Killzone ichida bo'lsa (zona, boshlanganiga necha daqiqa, mahalliy vaqt), aks holda None.
    def is_crypto_symbol(symbol: str) -> bool
    def session_verdict(symbol: str, now_utc: Optional[datetime], cfg: Optional[Dict] = None) -> Tuple[bool, str, str]  # (ruxsat, zona, izoh). Izoh Telegram/AI uchun o'zbekcha qisqa matn.
utils/shadow_journal.py — Soya (shadow) rejimi jurnali va R-birlik statistikasi.
    def symbol_key(symbol: Any) -> str  # 'EUR/USD', 'EURUSDm', 'EURUSD.a' -> harf-raqamli katta shakl (moslash uchun).
    def pip_size(symbol: Any) -> float  # 1 pip narxda qancha: forex 0.0001 (JPY 0.01), metall 0.1, boshqalar 1.0.
    def compute_r(direction: str, entry: float, sl: float, exit_price: float) -> float  # R-birlik natija: (chiqish - kirish) / |kirish - SL|; SELL uchun ishora teskari.
    def compute_stats(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]  # Yopilgan (WIN/LOSS/BE) qatorlar bo'yicha statistika. OPEN/EXPIRED hisobga kirmaydi.
    class ShadowJournal  # SQLite asosidagi soya jurnali (har amal alohida ulanish; thread-xavfsiz).
        def __init__(self, db_path: str = DEFAULT_DB_PATH)
        def record_signal(self, *, symbol: str, direction: str, timeframe: str = "", entry: float, sl: float, tp1: float, tp2: Optional[float] = None, ai_verdict: str = "APPROVE", quality_score: Optional[float] = None, session: str = "", expected_entry: Optional[float] = None, now: Optional[datetime] = None) -> int  # Signalni jurnalga yozadi va id qaytaradi. Noto'g'ri ma'lumotda ValueError.
        def record_fill(self, symbol: str, direction: str, fill_price: Any, now: Optional[datetime] = None, max_age_hours: float = FILL_MAX_AGE_HOURS) -> Optional[Dict[str, Any]]  # MT5 haqiqiy kirish narxini eng yangi mos APPROVE/NO_AI signalga bog'laydi.
        def settle(self, row: Dict[str, Any], df: Any, now: Optional[datetime] = None, max_age_hours: float = EXPIRE_AFTER_HOURS) -> Optional[str]  # Virtual natija: signaldan keyingi shamlar high/low (utils/outcome.py).
        def close_signal(self, sig_id: int, exit_price: Any, now: Optional[datetime] = None) -> Optional[str]  # Tashqi/qo'lda yopilish (masalan MT5 bitimi BE da yopildi): R hisoblanadi,
        def get(self, sig_id: int) -> Optional[Dict[str, Any]]
        def open_signals(self) -> List[Dict[str, Any]]
        def recent(self, limit: int = 20) -> List[Dict[str, Any]]  # Eng so'nggi signallar (yangisi birinchi), dashboard tarixi uchun.
        def report(self, since: Optional[datetime] = None, until: Optional[datetime] = None) -> List[Dict[str, Any]]  # APPROVE / REJECT / BARCHA guruhlari (signal vaqti [since, until) oralig'ida).
        def closed_r_values(self, verdict: Optional[str] = None, since: Optional[datetime] = None) -> List[float]  # Yopilgan (WIN/LOSS/BE) signallarning R qiymatlari, signal vaqti bo'yicha tartibda.
    def dashboard_summary(journal: "ShadowJournal", now: Optional[datetime] = None, days: int = 7, recent: int = 20) -> Dict[str, Any]  # Dashboard kartasi uchun: so'nggi `days` kun guruhlari + oxirgi signallar (JSON-xavfsiz).
    def report_csv_rows(report: Iterable[Dict[str, Any]]) -> List[Dict[str, str]]  # Hisobot guruhlarini CSV qatorlariga aylantiradi (REPORT_COLUMNS tartibida).
    def write_report_csv(report: Iterable[Dict[str, Any]], path: str) -> str  # Hisobotni CSV ga yozadi (papka yo'q bo'lsa yaratadi). Yozilgan yo'lni qaytaradi.
    def format_report_text(report: Iterable[Dict[str, Any]]) -> str  # Konsol/Telegram uchun qisqa jadval.
utils/shadow_jsonl.py — v27.6 soya jurnali: ``data/shadow_journal.jsonl`` (har qator = bitta JSON signal).
    def compute_r_multiple(direction: str, entry: float, sl: float, exit_price: float) -> float  # Bitim natijasini R birligida hisoblaydi (1R = |entry - sl|).
    def record_signal(symbol: str, direction: str, timeframe: str, entry: float, sl: float, tp1: float, tp2: Optional[float] = None, ai_verdict: str = "APPROVE", quality_score: float = 0.0, session: str = "", expected_entry: Optional[float] = None, actual_fill: Optional[float] = None, slippage_pips: float = 0.0, journal_path: str = DEFAULT_JOURNAL_PATH, timestamp_utc: Optional[str] = None) -> Dict[str, Any]  # Yangi signalni JSONL jurnaliga qo'shadi va yozuvni qaytaradi.
    def load_entries(journal_path: str = DEFAULT_JOURNAL_PATH) -> List[Dict[str, Any]]  # Jurnaldagi hamma yozuvlar (fayl yo'q bo'lsa bo'sh ro'yxat).
    def update_entry_outcome(entry_id: str, status: str, exit_price: Optional[float] = None, result_r: Optional[float] = None, journal_path: str = DEFAULT_JOURNAL_PATH) -> bool  # Ochiq yozuvni natija (WIN / LOSS / BE ...) va R-birlik bilan yangilaydi.
    def summarize_group(entries: Iterable[Dict[str, Any]]) -> Dict[str, Any]  # R-statistika, Expectancy va Profit Factor (yopiq yozuvlar bo'yicha).
    def summarize_journal(entries: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]  # ALL, APPROVE va REJECT guruhlari bo'yicha solishtirma hisobot.
    def export_weekly_csv(entries: Iterable[Dict[str, Any]], csv_path: str = "data/weekly_report.csv") -> str  # Guruh xulosasi va hamma yozuvlarni CSV ga eksport qiladi (yo'lni qaytaradi).
utils/signal_gate.py — Bir xil setup AI ga va Telegramga qayta-qayta yuborilmasin.
    class SignalGate
        def __init__(self, window_min: float = 60)
        @staticmethod def window_for_timeframe(timeframe: str) -> int  # Taymfreym uzunligi, lekin 30 daqiqadan kam emas (noma'lum bo'lsa 60).
        def allow(self, symbol: str, direction: str, now: Optional[datetime] = None) -> bool  # True: setup yangi, qayta ishlansin (va darvoza yopiladi).
        def release(self, symbol: str, direction: str) -> None  # Ishlov muvaffaqiyatsiz (masalan AI ishlamadi): qayta urinish mumkin.
utils/signal_reconcile.py — MT5 yopilgan bitimlarini PENDING signallarga bog'lash (sof funksiyalar).
    def symbols_match(signal_symbol, broker_symbol) -> bool  # 'EUR/USD' ≈ 'EURUSD', 'EURUSDm', 'EURUSD.r' (broker qo'shimchalari bilan).
    def build_closed_positions(deals: Iterable, open_position_ids: Iterable[int] = ()) -> List[ClosedPosition]  # Deallarni pozitsiya bo'yicha guruhlab, TO'LIQ yopilgan pozitsiyalarni beradi.
    def match_signal(sig: dict, positions: Iterable[ClosedPosition], claimed: Set[int], server_offset_sec: Optional[int] = 0) -> Optional[ClosedPosition]  # Signalga mos yopilgan MT5 pozitsiyasi (yoki None).
    def classify(sig: dict, pos: ClosedPosition, breakeven_eps: float = BREAKEVEN_EPS) -> Tuple[str, float]  # (natija nomi, R). Nom — pul natijasi bo'yicha; R — asl risk masofasiga nisbatan.
    def estimate_server_offset(tick_time: float, now_utc: float) -> Optional[int]  # Broker server vaqtining UTC dan farqi (soniya), chorak soatga yaxlitlangan.
    def result_icon(result) -> str  # 'WIN', 'WIN (TP1)', 'LOSS (MT5)' ... -> belgi. Noma'lum natija: '•'.
utils/smc_fibo_patterns.py — Fibonachchi + Engulfing va Order Block funksiyalari (v27.5 dan ko'chirilgan).
    def detect_engulfing(df: Optional[pd.DataFrame]) -> Dict[str, bool]  # Bullish va Bearish Engulfing shamlarini aniqlaydi (oxirgi ikki sham).
    def detect_order_blocks(df: Optional[pd.DataFrame], lookback: int = 30) -> Dict[str, Optional[Tuple[float, float]]]  # Impulsdan oldingi oxirgi qarama-qarshi shamni (Order Block) topadi.
    def calc_fibo_engulfing_levels(direction: str, swing_low: float, swing_high: float) -> Dict[str, float]  # 0.382-0.786 kirish zonasi va 1.272 / 1.618 maqsadlari (03_Fibo_Engulfing).
utils/smc_sessions.py — SMC sessiyalar va Killzone moduli (Marcos Leitao 6-bob), v27.5 dan ko'chirilgan.
    def get_session_info(ts: Optional[datetime] = None) -> Dict[str, object]  # Berilgan vaqt (UTC; naive = UTC) uchun sessiya va Killzone holati.
    def current_session(ts: Optional[datetime] = None) -> Dict[str, object]  # ``get_session_info`` natijasi + ``name`` kaliti (v27.5 bot.py shuni kutadi).
    def detect_asian_sweep(df: Optional[pd.DataFrame], asian_lookback: int = 20) -> Dict[str, bool]  # Oldingi ``asian_lookback`` sham diapazoni likvidligi olinganmi (v27.5).
    def detect_asian_range_sweep(df: Optional[pd.DataFrame], asian_lookback: int = 20) -> Dict[str, object]  # Oxirgi sham kunining HAQIQIY Osiyo oynasi (00:00-05:00 UTC) bo'yicha sweep.
utils/sms.py
    def send_signal_sms(symbol, side, price, tp, sl)  # Savdo signalini qisqa SMS shaklida yuborish
utils/spread_guard.py — Spread tekshiruvi (sof funksiyalar, MetaTrader5 ga bog'liq emas).
    class SpreadVerdict  # Spread tekshiruvi natijasi.
    def classify_symbol(symbol: str) -> str  # 'forex' | 'metal' | 'crypto' | 'other'.
    def parse_limit(raw: Any, default: float) -> float  # DB dagi limit qiymatini o'qiydi. Noto'g'ri, nol yoki manfiy bo'lsa — standart.
    def evaluate_spread(symbol: str, digits: int, point: float, spread_points: Optional[float], price: float, sl_distance: Optional[float], max_pips: float = DEFAULT_MAX_PIPS, max_sl_pct: float = DEFAULT_MAX_SL_PCT, max_price_pct: float = DEFAULT_MAX_PRICE_PCT) -> SpreadVerdict  # Joriy spread ruxsat etilgan chegarada ekanini baholaydi.
utils/telegram.py
    class TelegramNotifier
        def __init__(self, config, lock)
        async def get_ai_analysis(self, prompt, uid, context="technical", image_data=None)
        async def get_session(self)
        async def _mt5_monitor_loop(self)  # TP1 ga yetganda 50% qisman yopish va Auto-Breakeven (BU) nazorati.
        async def _flush_risk_alerts(self)  # MT5 kill-switch ogohlantirishlarini adminlarga yuboradi.
        def _sync_kill_switch_alert(self, msg: str) -> bool  # MT5Client bildirgichi (v27.6): ishlayotgan event loopda xabarni rejalashtiradi.
        def _redact(self, value) -> str  # Xato matnidagi bot tokenini yashiradi (Bot API URL'i token'ni o'z ichiga oladi).
        @staticmethod def _retry_after(body: str) -> float  # 429 javobidagi kutish vaqti (soniya); topilmasa 1, ko'pi bilan 30.
        async def send(self, text: str, cid=None, kb=None)
        def get_active_user_ids(self) -> list  # Signallarni qabul qilishi kerak bo'lgan ACTIVE foydalanuvchilar (adminlardan tashqari).
        async def send_action(self, cid, action="typing")
        async def send_photo(self, photo: bytes, caption: str = "", cid=None, kb=None)
        async def poll_updates(self, bs)
        def _settings_kb(self, bs) -> str
        @staticmethod def _pos_limit_value(raw) -> int  # DB dagi limitni butun songa aylantiradi (buzuq qiymat: standart 1, manfiy: 0).
        @staticmethod def pos_limit_label(raw) -> str  # Instrument limiti yozuvi: '1 ta', '3 ta' yoki 'Cheklovsiz' (0).
        @staticmethod def pos_limit_keyboard(raw) -> dict  # 1 / 2 / 3 / Cheklovsiz (0) inline tugmalari; joriy tanlov ✅ bilan.
        @staticmethod def pct_limit_keyboard(prefix: str, low: int, mid: int, high: int) -> dict  # Haftalik / umumiy DD limiti tugmalari: low / mid / high % va O'chirish (0).
        def _risk_limit_confirmation(self, alias: str) -> str  # Saqlangan limit haqida tasdiq xabari (qiymat bazadan qayta o'qiladi).
        async def _send_mt5_menu(self, uid: str)
        async def _send_open_positions(self, uid: str)
        async def _send_account_dashboard(self, uid: str, acc_id: int)
        async def _send_account_positions(self, uid: str, acc_id: int)
        async def _send_account_pro_stats(self, uid: str, acc_id: int)
        async def _send_full_status(self, uid: str, bs: dict, cfg_full: dict)
        async def _send_robots_menu(self, uid: str)
        async def _send_users_list(self, uid: str)
        def _load_sub_plans_list(self) -> list
        def _save_sub_plans_list(self, plans_list: list) -> None
        def _get_sub_plans(self) -> dict
        async def _send_sub_admin_settings(self, uid: str)
        def _sub_contact_row(self) -> list
        async def _send_subscription_menu(self, uid: str)
        async def _send_photo_by_id(self, cid: str, file_id: str, caption: str, kb: str = None)
        async def _mt5_open_tp_button(self, data: str, uid) -> None  # `mt5_open_tp:<hash>:<1|2|3>`: signalni tanlangan TP bilan BITTA bitim qilib ochadi.
        async def _mt5_open_split_button(self, data: str, uid) -> None  # `mt5_open_split:<hash>`: signalni TP1/TP2/TP3 leglariga bo'lib ochadi.
        async def handle_update(self, u, bs, cfg_full, sess, off_file)
utils/telegram_text.py — Telegram HTML matnini xavfsiz bo'lish (sof funksiyalar, tarmoqsiz).
    def utf16_len(s: str) -> int  # Telegram o'lchaydigan uzunlik: UTF-16 kod birliklari (emoji 2 ta).
    def is_balanced(text: str) -> bool  # Barcha teglar to'g'ri ochilib-yopilganmi.
    def to_plain(text: str) -> str  # HTML dan oddiy matn (parse_mode siz qayta yuborish uchun).
    def split_html(text: str, limit: int = 4000) -> List[str]  # Matnni limit (UTF-16) dan oshmaydigan, teglari yopilgan bo'laklarga bo'ladi.
    def split_caption(text: str, limit: int = 1024) -> Tuple[str, str]  # (sarlavha, qoldiq). Sarlavha limit ga sig'ib, teglari to'g'ri yopilgan bo'ladi.
utils/tg_channel_reader.py — TG Channel Reader (Telethon) — Yopiq va ochiq Telegram kanallardan xabarlarni o'qib AI analizga berish.
    def secure_session_file(path_base=None) -> None  # Telethon sessiya fayli Telegram hisobiga to'liq kirish beradi (parolsiz).
    def get_tg_api_credentials() -> Tuple[Optional[int], str]  # '.env' yoki muhitdan TG_API_ID va TG_API_HASH ni o'qish.
    def save_tg_api_to_env(api_id: str, api_hash: str, env_path: str = ".env") -> bool  # TG_API_ID va TG_API_HASH ni .env faylga saqlash (boshqa kalitlarni buzmasdan).
    def has_session_file() -> bool
    async def start_phone_login(uid: str, phone: str) -> Tuple[bool, str]  # Telefon raqamga Telegram tasdiqlash kodini yuborish.
    async def finish_phone_login(uid: str, code: str = "", password: str = "") -> Tuple[bool, str]  # SMS/Telegram kod (va kerak bo'lsa 2FA parol) bilan kirishni yakunlash.
    async def fetch_channel_messages(channel_ref: str, limit: int = 50) -> Tuple[bool, str]  # Yopiq yoki ochiq kanaldan oxirgi N ta xabarni o'qish.
utils/timeframes.py — Vaqt oynalari: skaner oynasiga mos HAQIQIY yuqori oynani tanlash (MTF).
    def resolve_htf(base_tf: str, mtf_cfg: Optional[Mapping] = None) -> str  # `mtf.higher_tf` berilgan bo'lsa shuni, aks holda avtomatik yuqori oyna.
utils/tradingview.py — GEMINI V20 BOT - TradingView Data Client (ASYNCHRONOUS)
    class TradingViewClient  # TradingView dan API kalitsiz OHLCV ma'lumotlarini asinxron olish
        def __init__(self)
        async def get_session(self) -> aiohttp.ClientSession
        async def close(self)
        async def fetch_ohlcv(self, symbol: str, timeframe: str = '5m', limit: int = 300) -> Optional[pd.DataFrame]
utils/web_search.py — WebSearch — Real vaqtda internet qidiruvi (CBU.uz kurslar, Ob-havo, DuckDuckGo)
    def web_search(query: str, max_results: int = 3) -> str  # CBU.uz + Ob-havo + DuckDuckGo Instant Answer / HTML fallback.
utils/webhook_guard.py — Webhook xavfsizligi: sirni tekshirish, signalni validatsiya qilish, eskirgan
    class WebhookError(ValueError)  # Webhook ma'lumoti yaroqsiz (xabarda aybdor maydon nomi bo'ladi).
    def secret_matches(provided: Any, expected: str) -> bool  # Doimiy vaqtda taqqoslash. Sir sozlanmagan bo'lsa HECH QACHON mos kelmaydi.
    def validate_signal(data: Any, allowed_symbols: Iterable[Any]) -> Dict[str, Any]  # Webhook JSON'ini tekshirib, FAQAT ruxsat etilgan maydonlarni qaytaradi.
    def is_stale(received_at: Any, now: Optional[float] = None, max_age_sec: float = 300.0) -> bool  # Navbatda uzoq turib qolgan (yoki vaqti noma'lum) signal ishonchsiz.
utils/webhook_queue.py — Webhook navbati (data/webhook_queue.json).
    def push(item: Dict[str, Any], max_len: int = 100, now: Optional[float] = None) -> None  # Signalni navbat oxiriga qo'shadi (qabul qilingan vaqti bilan).
    def drain() -> List[Dict[str, Any]]  # Navbatni o'qiydi va bo'shatadi (bitta qulf ostida: yozuv yo'qolmaydi).
utils/websocket_client.py
    class BinanceWS  # Binance real-time price stream manager
        def __init__(self, symbols: List[str], callback: Callable[[str, float], None])
        def start(self)  # WS stramni alohida threadda ishga tushirish
        def stop(self)
```

**scripts/**

```text
scripts/backtest_r.py — Halol R-asosli backtest (botning o'z indikatori bilan, Telegramsiz).
    def build_parser() -> argparse.ArgumentParser
    def load_config(path: str) -> Dict[str, Any]  # YAML ni o'qiydi; fayl yo'q bo'lsa ``{}``; mapping bo'lmasa ``ValueError``.
    def resolve_symbols(cfg: Mapping[str, Any], arg: Optional[Sequence[str]]) -> List[str]
    def resolve_timeframe(cfg: Mapping[str, Any], arg: Optional[str]) -> str
    def resolve_min_quality(cfg: Mapping[str, Any], arg: Optional[float]) -> float
    def htf_rule(base_tf: str, htf_tf: str) -> Optional[str]  # Yuqori oyna uchun pandas qoidasi (bazadan yuqori bo'lmasa ``None``).
    def csv_name(symbol: str) -> str  # Simvoldan xavfsiz fayl nomi: faqat harf/raqam/_-, papkadan chiqib ketmaydi.
    def load_csv(directory: str, symbol: str, since: Optional[str] = None) -> Optional[Any]
    def load_yahoo(symbol: str, tf: str, max_bars: int) -> Optional[Any]  # Jonli bot bilan bir xil qatlam: ``utils.exchange`` (yfinance).
    def load_ccxt(symbol: str, tf: str, since: Optional[str], max_bars: int) -> Optional[Any]  # Binance ochiq OHLCV (kalit kerak emas), sahifalab yuklanadi.
    def load_symbol(symbol: str, tf: str, args: argparse.Namespace) -> Optional[Any]
    def default_generate_factory(cfg: Mapping[str, Any], tf: str) -> Callable[..., Any]  # Jonli botdagi ``GeminiIndicator.generate_signal`` ni ``generate`` ga o'raydi.
    def write_trades_csv(path: str, results: Mapping[str, bt.CollectResult], cost: float) -> int  # Savdolar ro'yxatini CSV ga yozadi (maxfiy ma'lumot yo'q); qatorlar soni.
    def main(argv: Optional[Sequence[str]] = None, *, generate_factory: Optional[GenerateFactory] = None) -> int
scripts/check_install.py — O'rnatishni tekshirish: "bot ishlamadi" bo'lsa shu skriptni ishga tushiring.
scripts/export_journal.py — Savdo jurnalini CSV ga chiqarish (kitob: barcha savdolarni jurnalga yozing).
scripts/genetic_index.py — GENETIK_KOD.md dagi AUTO bloklarni koddan yangilaydi yoki tekshiradi.
    def main(argv=None) -> int
scripts/kb_tekshiruv.py — Bilim bazasi qamrovini tekshirish (kitob talablari kalit so'zlari bormi).
scripts/profit_probability.py — Foyda ko'rish ehtimoli: soya jurnali natijalaridan yoki stsenariy formulasidan.
    def build_parser() -> argparse.ArgumentParser
    def main(argv: Optional[List[str]] = None) -> int
scripts/risk_guard_settings.py — MT5 risk sozlamalarini ko'rish/o'zgartirish.
scripts/update_requirements.py — requirements.txt ni o'rnatilgan kutubxonalar versiyalari bilan to'ldirish.
scripts/weekly_report.py — Soya jurnali bo'yicha haftalik hisobot (APPROVE / REJECT / BARCHA) -> CSV.
    def build_parser() -> argparse.ArgumentParser
    def main(argv: Optional[List[str]] = None) -> int
```
<!-- /AUTO:modules -->

---

## 4. Sozlamalar (.env, settings.yaml, bazadagi sozlamalar)

Sirlar **faqat `.env`** da (git ga kirmaydi). `settings.yaml` da token/kalit bo'lishi mumkin bo'lsa ham, `.env` ustun.

### 4.1 Muhit o'zgaruvchilari (avtomatik ro'yxat)

<!-- AUTO:env_vars -->
`CLAUDE_API_KEY`, `COMPUTERNAME`, `DASHBOARD_HTTPS`, `DASHBOARD_PASSWORD`, `DASHBOARD_SECRET_KEY`, `DASHBOARD_SYNC_STATE`, `DB_PATH`, `GEMINI_API_KEY`, `GEMINI_API_KEYS`, `INFOBIP_API_KEY`, `INFOBIP_BASE_URL`, `INFOBIP_SENDER`, `LICENSE_DB_PATH`, `MJ_ADMIN_SECRET`, `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`, `PYTHONANYWHERE_DOMAIN`, `RAG_OCR`, `RAG_OCR_DPI`, `RAG_OCR_LANGS`, `ROBOT_ENV_PASSTHROUGH`, `SMS_RECIPIENT`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TG_API_HASH`, `TG_API_ID`, `VIRUSTOTAL_API_KEY`, `WEBHOOK_SECRET`
<!-- /AUTO:env_vars -->

Asosiylari: `TELEGRAM_BOT_TOKEN` (bot tokeni), `TELEGRAM_CHAT_ID` (admin ID lar, vergul bilan; bo'lmasa `settings.telegram.chat_id`),
`GEMINI_API_KEY`/`GEMINI_API_KEYS` (vergul bilan ko'p kalit, har biri > 20 belgi), `CLAUDE_API_KEY` (ixtiyoriy; xato bo'lsa Gemini ga o'tadi),
`WEBHOOK_SECRET` (bo'lmasa `/webhook` 503), `DASHBOARD_PASSWORD` + `DASHBOARD_SECRET_KEY`, `MT5_LOGIN/PASSWORD/SERVER` (ixtiyoriy,
asosiy yo'l — MT5 hisoblar jadvali), `DB_PATH` (sukut `logs/bot_data.db`), `MJ_ADMIN_SECRET`/`LICENSE_DB_PATH` (litsenziya serveri),
`TG_API_ID/TG_API_HASH` (kanal o'qish), `RAG_OCR*` (skaner PDF), `INFOBIP_*`/`SMS_RECIPIENT` (SMS). `.env.example` shu nomlarni qiymatsiz beradi.

### 4.2 `config/settings.yaml` tuzilmasi

```yaml
exchange: {name: yahoo, testnet: true}
telegram: {enabled: true, chat_id: [<admin ID>]}      # token .env da
gemini_ai: {enabled: true, model: models/gemini-2.5-flash}
timeframe: 15m                                         # 5m | 15m | 1h | 4h
symbols: [XAU/USD, EUR/USD, GBP/USD, USD/JPY, USD/CAD, USD/CHF, AUD/USD, NZD/USD]
smc: {swing_len: 5, min_quality: 75.0, signal_mode: "Faqat BOS", pivot_window: 5, ob_strength: 1.5}
tp: {tp1_mult: 1.5, tp2_mult: 3.0, tp3_mult: 5.0}      # kod sukuti 1.5 / 2.5 / 4.0
trend: {risk_perc: 1.0, fibo_split_enabled: true, use_trail: true, trail_atr: 1.5}
filters: {use_rsi: true, use_volume: true, ...}
session: {enabled: true, ...}
mt5: {enabled: false}
log: {file: logs/bot.log, level: INFO, max_size_mb: 20}
```

Bot ishlayotganda `settings.yaml` Telegram polling siklida qayta o'qiladi; ba'zi sozlamalar menyudan yoziladi (`utils/optimizer_guard.update_yaml_key`).

### 4.3 Kod o'qiydigan `settings.yaml` kalitlari (avtomatik, regex bilan topilgan; to'liq bo'lmasligi mumkin)

<!-- AUTO:cfg_keys -->
- `mtf`: `ema_period`, `enabled`
- `news`: `block_after_min`, `block_before_min`, `block_signals`
- `risk`: `correlation_mode`, `correlation_window_hours`, `max_daily_losses`, `max_risk_pct`, `psychology`
- `scan`: `concurrency`, `pause_sec`
- `smc`: `asian_sweep`, `bos_fresh_only`, `closed_candle_only`, `counter_trend_tp`, `engulf_full`, `engulf_max_age`, `fibo_engulfing_enabled`, `fibo_target_tp2`, `fibo_tp_max_rr`, `genetic_autoapply`, `htf_alignment`, `min_quality`, `min_rr`, `ob_strength`, `pullback_enabled`, `pullback_max_age`, `pullback_require_pattern`, `pullback_zone`, `session_bonus`, `signal_cooldown_min`, `signal_mode`, `sl_buffer_atr`, `sweep_enabled`, `swing_len`, `tp_mode`
- `tp`: `tp1_mult`, `tp2_mult`, `tp3_mult`
- `trend`: `fibo_split_enabled`, `risk_perc`
- `web`: `password`
<!-- /AUTO:cfg_keys -->

Qiymat ma'nolari (sukut qavsda): `smc.min_quality` (70–75) signal sifat chegarasi; `smc.swing_len` (5) pivot oynasi;
`smc.signal_mode` matni `sweep`/`pullback`/`engulf` so'zlari bilan strategiyalarni yoqadi; `smc.htf_alignment` `block|score|off` (block);
`smc.bos_fresh_only` (true); `smc.ob_strength` (1.5 ATR); `smc.min_rr` (1.5); `smc.tp_mode` `rr|fibo` (rr); `smc.session_bonus`,
`smc.asian_sweep` (o'chiq); `smc.closed_candle_only` (o'chiq); `smc.signal_cooldown_min` (taymfreym, ≥ 30 daq); `scan.concurrency` (3), `scan.pause_sec` (10);
`mtf.enabled` (true); `risk.max_daily_losses` (2; 0 = o'chiq), `risk.correlation_mode` `off|warn|block` (block),
`risk.psychology.mode` `off|warn|block` (warn), `risk.max_risk_pct` (ixtiyoriy qat'iy chegara); `session.enabled` (o'chiq bo'lsa filtr hech narsani bloklamaydi);
`news.block_signals/block_before_min/block_after_min` (true/30/15).

### 4.4 Bazadagi sozlamalar (Telegram menyusidan o'zgaradi; `db.get_setting(kalit, sukut)`) — avtomatik

<!-- AUTO:db_settings -->
- `access_mode` (sukut 'PUBLIC')
- `admin_email` (sukut 'Madaminjonjorayev09@gmail.com')
- `admin_link` (sukut '@Madaminjon01')
- `ai_provider` (sukut 'GEMINI')
- `blocked_message_extra` (sukut '')
- `broadcast_signals` (sukut 'ON')
- `mt5_auto_quality` (sukut dinamik)
- `mt5_auto_trade` (sukut 'OFF')
- `mt5_daily_dd_pct` (sukut '3.0')
- `mt5_daily_dd_precheck` (sukut '1')
- `mt5_dollar_sl` (sukut '0')
- `mt5_dollar_tp` (sukut '0')
- `mt5_enabled` (sukut '0')
- `mt5_login` (sukut '')
- `mt5_max_open_risk_pct` (sukut '6.0')
- `mt5_max_pos_per_symbol` (sukut '1')
- `mt5_max_risk_pct` (sukut '3.0')
- `mt5_max_spread_pips` (sukut '3.5')
- `mt5_max_spread_sl_pct` (sukut '10')
- `mt5_password` (sukut '')
- `mt5_server` (sukut '')
- `mt5_total_dd_pct` (sukut '12.0')
- `mt5_tp_split` (sukut 'ON')
- `mt5_weekly_dd_pct` (sukut '6.0')
- `price_1m` (sukut "150 000 so'm")
- `price_1y` (sukut "1 200 000 so'm")
- `price_3m` (sukut "400 000 so'm")
- `price_lifetime` (sukut "2 500 000 so'm")
- `sub_card_number` (sukut "Admin bilan bog'laning")
- `sub_card_number` (sukut '')
- `sub_card_owner` (sukut '')
- `sub_plans_json` (sukut '')
<!-- /AUTO:db_settings -->

MT5 risk kalitlari `utils/risk_settings.py` orqali tekshirilib yoziladi (`python scripts/risk_guard_settings.py`).
Limitlarda `0` = o'chiq (`mt5_daily_dd_pct` va `mt5_max_risk_pct` dan tashqari: ular `> 0`).

---

## 5. Ma'lumotlar bazasi

SQLite (`logs/bot_data.db`, `DB_PATH` bilan o'zgaradi); barcha so'rovlar parametrlangan. Vaqtlar **UTC** da saqlanadi
(`signals.time` — `YYYY-MM-DD HH:MM`, `signals.timestamp` — `YYYY-MM-DD HH:MM:SS`). Har so'rov `DatabaseManager._execute_query` orqali
(alohida ulanish; "database is locked" bo'lsa 5 martagacha qayta uriniladi), migratsiyalar `_init_db` da (ustun yo'q bo'lsa `ALTER TABLE`).

### 5.1 Jadvallar (avtomatik, `CREATE TABLE` va literal migratsiyalar)

<!-- AUTO:tables -->
`license_server.py`

```sql
server_settings(key TEXT PRIMARY KEY, value TEXT)
licenses(license_key TEXT PRIMARY KEY, owner_name TEXT, machine_id TEXT DEFAULT '', plan_name TEXT DEFAULT '1 Oy', plan_days INTEGER DEFAULT 30, status TEXT DEFAULT 'ACTIVE', expires_at TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP)
payments(id INTEGER PRIMARY KEY AUTOINCREMENT, client_name TEXT, machine_id TEXT, plan_name TEXT, screenshot_path TEXT, status TEXT DEFAULT 'PENDING', assigned_key TEXT DEFAULT '', created_at DATETIME DEFAULT CURRENT_TIMESTAMP)
tg_users(machine_id TEXT PRIMARY KEY, tg_chat_id TEXT, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP)
```

`utils/database.py`

```sql
mt5_trades(ticket INTEGER NOT NULL, login INTEGER NOT NULL DEFAULT 0, symbol TEXT, direction TEXT, entry REAL, sl REAL, tp1 REAL, tp2 REAL, initial_volume REAL, tp1_done INTEGER DEFAULT 0, no_partial INTEGER DEFAULT 0, created_at DATETIME DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (login, ticket))
history(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, symbol TEXT, side TEXT, entry REAL, result TEXT, r_gain REAL, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)
stats(key TEXT PRIMARY KEY, value TEXT)
chat_history(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, role TEXT, content TEXT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)
signals(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, symbol TEXT, direction TEXT, entry REAL, sl REAL, tp1 REAL, quality INTEGER, reason TEXT, result TEXT DEFAULT 'PENDING', sig_hash TEXT, realized_pnl REAL DEFAULT 0.0, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)
users(user_id TEXT PRIMARY KEY, username TEXT, first_name TEXT, last_name TEXT, status TEXT DEFAULT 'PENDING', role TEXT DEFAULT 'USER', plan_name TEXT DEFAULT '', expires_at TEXT DEFAULT '', joined_at DATETIME DEFAULT CURRENT_TIMESTAMP, last_active DATETIME DEFAULT CURRENT_TIMESTAMP)
subscription_payments(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, username TEXT DEFAULT '', first_name TEXT DEFAULT '', plan_code TEXT NOT NULL, plan_name TEXT NOT NULL, plan_days INTEGER NOT NULL, price TEXT DEFAULT '', photo_file_id TEXT DEFAULT '', status TEXT DEFAULT 'PENDING', created_at DATETIME DEFAULT CURRENT_TIMESTAMP)
-- migratsiya: mt5_trades + no_partial INTEGER DEFAULT 0
```

`utils/mt5_client.py`

```sql
mt5_accounts(id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT DEFAULT '', login INTEGER NOT NULL, password TEXT NOT NULL, server TEXT NOT NULL, terminal_path TEXT DEFAULT '', is_active INTEGER DEFAULT 0, auto_copy INTEGER DEFAULT 1, created_at DATETIME DEFAULT CURRENT_TIMESTAMP, UNIQUE(login, server))
```

`utils/robot_manager.py`

```sql
robots(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, robot_type TEXT, file_path TEXT, symbol TEXT, timeframe TEXT, magic_number INTEGER, max_lot REAL DEFAULT 0.20, status TEXT DEFAULT 'STOPPED', pid INTEGER DEFAULT 0, created_at DATETIME DEFAULT CURRENT_TIMESTAMP)
```

`utils/shadow_journal.py`

```sql
shadow_signals(id INTEGER PRIMARY KEY AUTOINCREMENT, sig_hash TEXT NOT NULL UNIQUE, timestamp_utc TEXT NOT NULL, symbol TEXT NOT NULL, direction TEXT NOT NULL, timeframe TEXT, entry REAL NOT NULL, sl REAL NOT NULL, tp1 REAL NOT NULL, tp2 REAL, ai_verdict TEXT NOT NULL, quality_score REAL, session TEXT, expected_entry REAL, actual_fill REAL, slippage_pips REAL, status TEXT NOT NULL DEFAULT 'OPEN', result_r REAL, exit_price REAL, closed_at TEXT)
```
<!-- /AUTO:tables -->

Qo'shimcha migratsiyalar (kodda ro'yxat orqali): `signals.mt5_ticket INTEGER` (MT5 pozitsiyasini signalga bog'lash),
`signals.sl/tp1/quality/reason/result/sig_hash/realized_pnl`, `users.plan_name/expires_at`; `mt5_trades` eski jadvaldan
`(login, ticket)` kalitiga bitta tranzaksiyada ko'chiriladi (`_migrate_mt5_trades_login`).

### 5.2 `signals.result` qiymatlari va ma'nosi

| Qiymat | Kim yozadi | Ma'nosi |
|---|---|---|
| `PENDING` | `add_signal` | Natija kutilmoqda |
| `WIN (TP1)` / `LOSS (SL)` | virtual monitor (`utils/outcome`) | Sham high/low bo'yicha TP1 yoki SL ga tegdi (bir shamda ikkalasi: LOSS) |
| `WIN (MT5)` / `LOSS (MT5)` / `BE (MT5)` | `_reconcile_signals_with_mt5` | MT5 dagi haqiqiy yopilgan pozitsiya (pul natijasi; R haqiqiy yopilish narxidan) |
| `WIN` / `LOSS` / `SKIP` | tugmalar `sig_tp/sig_sl/sig_skip` (`mark_signal_result`) yoki jonli tekshiruv | Qo'lda belgilangan |
| `TIMEOUT` (12 soat) / `EXPIRED` (48 soat) / `IGNORED (OLD)` | `_process_pending_signals` | Eskirgan yoki SL/TP siz eski yozuv |

`DatabaseManager._result_class` natija nomlarini `WIN|LOSS|SKIP|OTHER` ga keltiradi. Statistika (`get_stats`) `history` jadvalidagi
WIN/LOSS larni sanaydi (`total` = TP + SL), `total_signals` = barcha signallar, `pending` = `PENDING` soni. **AI rad etgan signal
`signals` ga yozilmaydi** (u faqat Telegramga "AI RAD ETDI" xabari va soya jurnaliga tushadi).

### 5.3 Boshqa saqlash joylari

`data/shadow_journal.db` (soya jurnal: AI APPROVE/REJECT/NO_AI signallari va natijalari), `data/shadow_journal.jsonl`,
`mt5_accounts` jadvali (`utils/mt5_client.py`, ko'p hisob: `login, password, server, terminal_path, is_active, auto_copy`; parol bazada),
`static/charts/<simvol>.png` (dashboard grafiklari), `bilim_bazasi/` (RAG manbalari).

---

## 6. Signal hayoti: skanerdan natijagacha

### 6.1 Parallel halqalar (`GeminiBot.run`, `asyncio.gather`)

| Halqa | Davr | Vazifa |
|---|---|---|
| `telegram.poll_updates` | uzluksiz (`getUpdates`, timeout 30 s) | Xabar/tugmalar; birinchi marta `_mt5_monitor_loop` ni ishga tushiradi (Auto-BU, har 8 s) |
| `_market_loop` | har sikl oxirida 180 s | Startup xabari + klaviatura, `_scan_all` |
| `_ai_loop` | 2 s | `bot_state['ai_requests']` navbati (≤ 50), so'rovlar orasida 3 s |
| `_monitor_loop` | 300 s | `_reconcile_signals_with_mt5` → virtual natija (PENDING signallar) |
| `_webhook_loop` | 2 s | `webhook_queue.drain()` → tekshiruv → signal |
| `_heartbeat_loop` | 300 s | `data/heartbeat.txt`; har soatda "Bot ishlayapti" |
| `_price_alert_loop` | 30 s | Narx alertlari (1m high/low kesishi yoki 0.1% yaqinlik) |
| `_session_reminder_loop` | 60 s | Killzone eslatmalari |
| `_shadow_loop` | 300 s | Soya jurnal natijalari |
| `_dashboard_state_loop` | 30 s | Dashboard holati |

`panic_request` bayrog'i o'rnatilsa skaner va monitor 30 s kutadi (PANIC rejimi). *Kuzatuv:* `_news_loop` (fundamental yangilik
ogohlantirishi, 15 daq) metodi bor, lekin `run()` ro'yxatida va boshqa joyda ishga tushirilmaydi (12-bo'lim).

### 6.2 Skanerlash (`_scan_all` → `_scan_symbol`)

1. `scan.concurrency` (3) ta simvol bir vaqtda (`Semaphore`), har biridan keyin `scan.pause_sec` (10 s). Simvol xatosi siklni to'xtatmaydi.
2. `exchange.fetch_ohlcv(symbol, timeframe, limit=200)`; `smc.closed_candle_only` bo'lsa yopilmagan sham tashlanadi.
3. `_process_pending_signals(symbol, df)`: shu simvolning PENDING signallari uchun joriy narx TP1/SL ga yetgan bo'lsa `WIN`/`LOSS`;
   12 soatdan keyin `TIMEOUT` (+ xabar), 48 soatdan keyin `EXPIRED`.
4. HTF trend: `watcher.get_cached_trend` yoki `get_htf_trend` (EMA200 holati; 1h → 4h; `mtf.enabled`), `htf_df` 250 sham.
5. `GeminiIndicator(cfg).generate_signal(df, symbol, tf, loss_streak, htf_df)` (7.1) → `Signal` yoki `None`.
6. `sig.quality >= smc.min_quality` bo'lsa `_review_signal`; status `ok` bo'lmasa o'tkazib yuboriladi.
7. `generate_chart_buffer(df)` (PNG) → `TradeManager.process_and_send_signal(...)`.

### 6.3 Darvozalar tartibi (`_review_signal`) — o'zgarmas tartib

`yangilik bloki` (`_news_blocks`) → `kitob darvozalari` (`_book_gates`: sessiya → kunlik SL limiti → korrelyatsiya) →
`psixologiya darvozasi` (`_psychology_gate`: zarar seriyasi, kunlik signal soni, FOMO) → `SignalGate` (simvol+yo'nalish takrori) →
**AI tekshiruvi** (`ai_review_enabled` bo'lsa). Holatlar: `ok | news_blocked | session_blocked | daily_lock | correlated | psychology |
cooldown | ai_rejected | ai_error`. AI xatosi ("❌ ...") rad etish **emas**: darvoza ochiladi (`release`), keyingi skanerda qayta urinadi.
AI hukmi `parse_verdict` bilan o'qiladi (birinchi belgi hal qiladi; "NOT APPROVED" va "RAD ETILDI ... TASDIQLANDI" rad).
Webhook yo'li ham `_book_gates` va psixologiya darvozasidan o'tadi (FOMO siz).

### 6.4 Signalni yuborish (`TradeManager.process_and_send_signal`)

1. Takror tekshiruvi: `md5(f"{sym}:{dir}:{entry:.4f}")[:12]`, 30 daqiqa oynasi (`_is_duplicate`).
2. `db.add_signal(UTC 'YYYY-MM-DD HH:MM', sym, dir, entry, sl, tp1, int(quality), reason, sig_hash)`.
3. Balans: MT5 ulangan bo'lsa `min(balance, equity)`, aks holda `state.terminal.balance` (sukut 5000).
4. Risk: `trend.risk_perc`; ketma-ket zarar ≥ 3 → ÷2, ≥ 5 → ÷4 (`_get_effective_risk`).
5. `MT5Client.calculate_lot` (real lot) yoki "savdo ochilmaydi: sabab"; `position_sizer.format_position_line` qatori.
6. `notifier.pending_trade_signals[sig_hash] = {symbol, direction, entry, sl, tp1, tp2, tp3, lot, risk_pct}` (tugmalar uchun).
7. Avto-savdo: `mt5_auto_trade == ON` va `quality ≥ mt5_auto_quality` bo'lsa — `mt5_tp_split == ON` (sukut) → `open_trade_split_all_accounts`
   aks holda `open_trade_all_accounts` (TP = tp2 yoki tp1).
8. Xabar (HTML): sarlavha, yo'nalish, sifat, 1-kirish (`entry`), 2-kirish (`entry − (entry − sl)·0.382`), SL, TP1–TP3, asos, UZT vaqt (UTC+5),
   Position Sizing qatori, avto-savdo natijasi. Tugmalar: `✅ TP urdi / ❌ SL urdi / ⏭ O'tkazdim` (`sig_tp:`, `sig_sl:`, `sig_skip:`),
   `🎯 TP1/TP2/TP3` (`mt5_open_tp:<hash>:<1|2|3>`), `⚡ 3 ga bo'lib ochish` (`mt5_open_split:<hash>`). Rasm bo'lsa `send_photo`.
9. AI xulosasi alohida xabar. Faol (ACTIVE obunali) foydalanuvchilarga ham yuboriladi, lekin avto-savdo qatorisiz va MT5 tugmalarisiz.

### 6.5 Natijani aniqlash (monitor)

`_monitor_loop` har 300 s: (a) `_reconcile_signals_with_mt5` — MT5 yopilgan pozitsiyalarni PENDING signalga bog'laydi (7.6);
(b) qolgan PENDING signallar uchun signal vaqtidan keyingi 15m shamlar (`bars_needed`, `bars_since`) bo'yicha `evaluate_outcome`:
`WIN (TP1)` yoki `LOSS (SL)`; `history` ga yoziladi (`r_gain` = `tp.tp1_mult` yoki −1), virtual balans yangilanadi, `loss_streak` o'zgaradi.
Narx ma'lumoti kelmasa signal PENDING qoladi (`[MONITOR] ...: narx olinmadi`).

---

## 7. Algoritmlar va formulalar

### 7.1 SMC signal (`core/indicator.py::GeminiIndicator.generate_signal`)

Kirish: `df` (OHLCV, ≥ 50 sham), `htf_df` (ixtiyoriy). Qadamlar:
1. **HTF trend:** `htf_df` bo'lsa va ≥ 200 sham: `close > EMA200` → bullish, `<` → bearish, aks holda neutral.
2. **Pivotlar** (`smc_tools.pivot_flags(df, n)`, `n = smc.swing_len` ≥ 2): `ph[i] = high.shift(n) == high.rolling(2n+1).max()` (past uchun `min`);
   pivot `i−n` shamda, `i` shamda **tasdiqlanadi** va keyin o'zgarmaydi. Oxirgi tasdiqlangan pivot narxi daraja; pivot yo'q → daraja `None` (BOS berilmaydi).
3. **BOS/Sweep** (`_detect_structure_break`): joriy sham `high > oxirgi_pivot_high` bo'lsa: `close > daraja` → `bos_up` (faqat YANGI sinish:
   oldingi yopilish ≤ daraja, `smc.bos_fresh_only`), aks holda `sweep_up` (soya bilan o'tib, tana bilan qaytdi). Pastga mos ravishda `bos_down/sweep_down`.
4. **CHoCH** (`smc_tools.choch_flags`): struktura `market_structure` (oxirgi 2 pivot high va low: HH+HL → bullish, LH+LL → bearish, aks holda range);
   bearish + yopilish > oxirgi pivot high → `choch_up`; bullish + yopilish < oxirgi pivot low → `choch_down`.
5. **ATR(14)** = `rolling(14).mean(true_range)`; `recent_high/low` = oxirgi 100 sham `max(high)/min(low)`; zona (`_get_fibo_zone`):
   `retr = (high − price)/(high − low)`: `≥ 0.618` discount, `≤ 0.382` premium, aks holda equilibrium.
6. **Tetiklar:** BUY = `bos_up` yoki (`sweeps` va `sweep_down`) yoki Osiyo low sweep; SELL = `bos_down` yoki (`sweeps` va `sweep_up`) yoki Osiyo high sweep.
   `sweeps` = `min_quality ≤ 50` yoki `signal_mode` da "sweep" yoki `smc.sweep_enabled`. Sweep yo'nalishi: yuqoridagi likvidlik olinsa **SELL**, pastdagi **BUY**.
7. **HTF moslik** (`_alignment`, `smc.htf_alignment`): `block` (sukut) — qarshi trendda faqat mos CHoCH bo'lsa ruxsat va savdo `counter` (qisqa maqsad);
   `score`/`off` — qarshi trend faqat ballni kamaytiradi.
8. **SL / risk / RR:** BUY: `sl = recent_low − 0.5·ATR`, `risk = price − sl`, `rr = (recent_high − price)/risk`; SELL: `sl = recent_high + 0.5·ATR`,
   `risk = sl − price`, `rr = (price − recent_low)/risk`. `risk ≤ 0` → o'tkaziladi. `entry = price = oxirgi close`.
9. **POI** (`_poi`): yopilmagan FVG (oxirgi 100 sham: bullish `high[i−2] < low[i]`, bearish teskari; keyingi shamlar bo'shliqni yopmagan) va/yoki yangi
   Order Block (`smc_tools.find_order_block`: oxirgi 60 shamda tana ≥ `ob_strength·ATR` impuls, undan oldingi (5 sham ichida) oxirgi qarama-qarshi rangli sham;
   blok yopilish bilan buzilgan bo'lsa yaroqsiz; unga narx qaytib kirgan bo'lsa `mitigated`).
10. **Sifat** (7.2), `session_bonus` (+10 London/NY, −5 NY Lunch; faqat `smc.session_bonus`) qo'shiladi, `[0, 100]` ga qisqartiriladi; `q < smc.min_quality` → o'tkazilmaydi.
11. **Maqsadlar** (`_targets`): `tp = price ± risk·mult`, mult = `tp.tp1_mult/tp2_mult/tp3_mult` (sukut 1.5/2.5/4.0); trendga qarshi (`counter`) savdoda
    `smc.counter_trend_tp` (1.0/1.5/2.0). `smc.tp_mode: fibo` — TP1 = 1.272, TP2 = 1.618 kengayish, faqat `risk ≤ d1 < d2 ≤ fibo_tp_max_rr(6)·risk` bo'lsa; TP3 = `max(m3·risk, d2 + (d2 − d1))`.
12. **Asos matni:** `"SMC Setup (Q:{q}%)"` + teglar (`Sweep (likvidlik olindi)`, `Osiyo sweep`, `Sessiya +10`, `CHoCH (trendga qarshi, qisqa maqsad)`, `OB lo-hi`, `FVG lo-hi`).

BUY/SELL tetiklari ketma-ket tekshiriladi; birinchi yaroqli signal qaytadi. Hech biri bo'lmasa va kitob strategiyalari yoqilgan bo'lsa (7.3) ularga o'tiladi.

### 7.2 Sifat bali (`_quality`)

`30` (struktura) + `20` (BUY discount / SELL premium zonasi) + `20` (HTF trend qarshi emas: BUY uchun `≠ bearish`, SELL uchun `≠ bullish`) +
`20` (POI bor) + `5` (FVG va OB ikkalasi) + RR: `≥ 2.5` → `+10`, `≥ 1.5` → `+5`. Maksimum 100.

### 7.3 Kitob strategiyalari (sukut o'chiq; `smc.signal_mode` da "pullback" / "engulf" yoki `*_enabled`)

- **Pullback** (`smc_tools.pullback_setup`): oxirgi 60 shamdagi eng baland nuqta (≤ `pullback_max_age`=20 sham oldin) BOS bo'lishi kerak (oldingi pivot high sinishi);
  leg = swing low → BOS high ≥ ATR, leg boshi buzilmagan; kirish = close, `retrace = (leg_end − entry)/leg` ∈ `pullback_zone` (0.5–0.786);
  tasdiqlovchi sham shakli (`core/patterns.detect_patterns`) kerak (`pullback_require_pattern`); `SL = min(leg_start, OB.low) − sl_buffer_atr·ATR`;
  TP = `fib_price(leg_start, leg_end, 1.272 | tp2 | ≥2.0)`; `rr(TP1) ≥ min_rr`. SELL — narx o'qini teskari aylantirilgan (`_negate`) ko'zgu hisobi.
- **Fibo+Engulfing** (`fibo_engulfing_setup`): yutuvchi sham (≤ `engulf_max_age`=10 sham oldin) swing tepasida (≤ 5 sham), `fibo0` = swing high,
  `fibo1` = yutuvchi sham pasti, diapazon ≥ ATR; kirish zonasi 0.382–0.786; `SL = fibo0 + buffer`; TP1/TP2/TP3 = 1.272/1.618/2.0 kengayish; `rr ≥ min_rr`. BUY — ko'zgu.
- Sifat (`_quality_book`): Pullback 40 / Engulfing 45 boshlang'ich; HTF mos `+20` (neutral `+10`); pullback retrace 0.618–0.786 `+15` (aks holda `+5`);
  POI `+15`/`+10`; shakl: Engulfing/Star `+10`, boshqa `+5`; RR ≥ 2 `+10`, ≥ 1.5 `+5`. Bu strategiyalar trendga qarshi savdo qilmaydi.

### 7.4 Lot hisobi

- **MT5 (`utils/lot_sizing.py`):** `budget = equity·risk%/100`; `per_lot = (sl_distance/tick_size)·tick_value`; `lot = floor_to_step(budget/per_lot, step)`
  (**pastga** yaxlitlash, `Decimal`); `lot < vol_min` → savdo ochilmaydi (sabab: minimal lot riskdan oshadi); `min(lot, vol_max)`.
  `risk_check(volume, equity, sl_distance, tick_size, tick_value, max_risk_pct)` → `(ruxsat, risk $, risk %, sabab)`.
- **Signal xabaridagi taxminiy hajm (`utils/position_sizer.py`):** `risk$ = balans·risk%/100`; `sl_pips = |entry − sl|/pip_size`;
  `lot = floor_to_step(risk$/(sl_pips·pip_value_per_lot), step)`; `< min_lot` → `lot_size = 0`, `below_min = True` (lot "ko'tarilmaydi").
  `INSTRUMENT_SPECS`: XAU 0.01 pip=\$1; EUR/GBP/AUD/NZD 0.0001 pip=\$10; USD/CHF, USD/CAD, USD/JPY — kotirovka valyutasida (`pip_value_quote` 10/10/1000) kurs bo'yicha dollarga;
  kripto 1 birlik = 1 coin.
- **Spread (`utils/spread_guard.py`):** forex/metal — pip (`mt5_max_spread_pips`, 3.5); kripto/indeks — SL masofasining ulushi (`mt5_max_spread_sl_pct`, 10%) yoki narx foizi (0.5%).

### 7.5 Risk himoyalari (`utils/risk_guard.py`)

- `day_budget_check`: byudjet = `baza·limit%`; bugungi zarar (yopiq + suzuvchi) ayriladi; foyda byudjetni oshirmaydi; yangi savdo SL ga yetsa limitdan oshsa rad.
- `week_budget_check`: xuddi shunday, hafta boshi = dushanba 00:00 UTC (`week_start_utc`).
- `total_risk_check` + `open_risk_total`: ochiq pozitsiyalar jami riski ≤ `mt5_max_open_risk_pct` (6%); SL i yo'q pozitsiya noma'lum risk (bitta savdo limiti sifatida).
- `weekly_loss_status` / `total_drawdown_status`: hisob bo'yicha kill-switch. Zarar/drawdown limitga **yetganda (≥)** savdo bloklanadi; umumiy DD pik equity
  faqat oshganda yangilanadi; kill-switch **latch** (`mt5_kill_switch_<login>`), faqat `python scripts/risk_guard_settings.py kill_reset` bilan ochiladi.
  NaN/matn/baza ≤ 0 → xavfsiz tomonga (rad). `limit ≤ 0` → tekshiruv o'chiq.

### 7.6 Natija va MT5 moslashtirish

- **Virtual (`utils/outcome.py`):** signal vaqtidan *keyingi* shamlar (`bars_since`: signal shami o'rtasida bo'lsa tashlanadi); har shamda avval SL, keyin TP1 tekshiriladi
  (BUY: `low ≤ sl` → LOSS, `high ≥ tp1` → WIN; SELL teskari); bir shamda ikkalasi → **LOSS**. `resolve_exit` R: `yo'nalish·(chiqish − kirish)/|kirish − SL|`.
- **MT5 (`utils/signal_reconcile.py`):** `build_closed_positions` deallarni pozitsiya bo'yicha yig'adi (qisman yopish = bitta pozitsiya, yopilish narxi hajm-vaznli o'rtacha;
  depozit/ochiq pozitsiya tashlanadi). `match_signal`: bir xil simvol (`EURUSD`, `EURUSDm`, `EURUSD.r` mos) va yo'nalish; pozitsiya signaldan keyin (≥ −300 s) va ≤ 48 soat ichida ochilgan;
  kirish narxi signal kirishiga ≤ 1.5·|entry − sl| yaqin; boshqa signalga bog'lanmagan (`signals.mt5_ticket`); bir nechta nomzod → eng erta ochilgani.
  Deal vaqti broker server soatida: `estimate_server_offset` (yangi tick bilan, chorak soatga yaxlitlangan; ishonchsiz bo'lsa `None` → yuqori chegara 4 soatga kengayadi).
  `classify`: `pnl > 0.005` WIN (MT5), `< −0.005` LOSS (MT5), aks holda BE (MT5); `R = ±(yopilish − ochilish)/|entry − sl|` (SL siljitilgan bo'lsa ham haqiqiy narxdan).
  `history_window_end(now) = now + 1 kun` — `history_deals_get` ning barcha chaqiruvlarida (server soati UTC dan oldinda).

### 7.7 Intizom va psixologiya (sof funksiyalar)

- `utils/sessions.py`: killzonelar UZT (UTC+5): London 10:00–14:00, NY 17:00–20:00; Osiyo 05–10, "soxta tushlik" 16–17 ruxsat emas; kripto 24/7 (`crypto_mode`, sukut ogohlantirish).
- `utils/discipline.py`: bugungi (UTC) zararlar soni ≥ `risk.max_daily_losses` (2) → kun bo'yi to'xtatish (xabar kuniga bir marta); valyuta ekspozitsiyasi (BUY EUR/USD = EUR +1, USD −1);
  bir tomonlama umumiy ekspozitsiyali ochiq savdo bor bo'lsa `correlation_verdict` (`block` sukut; teskari tomon hedj hisoblanadi).
- `utils/psychology_guard.py`: ketma-ket zarar (12 soat oynasi), kunlik signal soni, FOMO (narx Fibo kirish zonasidan necha ATR uzoqlashgan); rejim `off|warn|block` (sukut warn).
- `utils/signal_gate.py`: (simvol, yo'nalish) bo'yicha oyna = `max(30, taymfreym daqiqasi)`; `allow` darvozani yopadi, `release` ochadi.

### 7.8 Ma'lumot yuklash (`utils/exchange.py`)

`SYMBOL_MAP`: `XAU/USD → GC=F` (har doim; `XAUUSD=X` delist), forex `EURUSD=X` shakli, kripto `BTC-USD`. `4h` — `1h` ni resample. Yahoo: bir vaqtda ≤ 2 so'rov
(`YAHOO_MAX_CONCURRENT`), 4 urinish (kutish 1/3/6 s + tasodifiy), `YAHOO_TIMEOUT_SEC = 20`; soatlik davr `period_for` (30/90/180/365/730 kun) kerakli shamlarga moslanadi
(`ceil(bars/100·7·1.25)+5` kun; yetmasa `next_period`), `PERIOD_DAYS` yuqori chegara (1h/4h = 730d, 15m/5m = 60d). `drop_unclosed` yopilmagan shamni tashlaydi.

---

## 8. MT5 savdo oqimi va himoyalar

**Ulanish.** `MT5Client` faol hisobni `mt5_accounts` jadvalidan oladi (`connect_account`, `restore_active_account`); `ensure_connected() -> (ok, matn)`;
MT5 Python kutubxonasi faqat Windows da; bo'lmasa `mt5 = None` va barcha MT5 funksiyalari "ulanmagan" qaytaradi.

**`open_trade` tartibi** (har qadam rad etsa savdo ochilmaydi): SL majburiy (yo'q/≤ 0/NaN → rad) → ulanish → kunlik zarar limiti → haftalik → umumiy DD (kill-switch) →
spread → bitta savdo riski (`mt5_max_risk_pct`) → `$-SL`/minimal masofa bo'yicha YAKUNIY SL ga risk qayta tekshiruvi → kunlik byudjet → haftalik byudjet → umumiy ochiq risk →
`order_send`. Pozitsiyalarni o'qib bo'lmasa savdo bloklanadi. Instrument limiti (`mt5_max_pos_per_symbol`) `check_duplicates=True` bo'lganda `open_trade` dan OLDIN
`_open_checked` ichida (`duplicate_position_note`) tekshiriladi.

**Ko'p hisob.** `open_trade_all_accounts` — `auto_copy` yoqilgan hisoblarning har birida (`account_session` kontekst menejeri); `mt5_trades` kaliti `(login, ticket)`.

**TP-split** (`mt5_tp_split`, sukut ON): `split_volume_for_targets(volume, targets, vol_min, vol_step)` — hajm lot qadami birligida teng bo'linadi, qoldiq birinchi leglarga,
min lotdan kichik leglar tashlanadi (XM qadam 0.01: 0.03 → 3 leg, 0.02 → TP1+TP2, 0.01 → faqat TP2). `open_trade_split_all_accounts`: SL majburiy va to'g'ri tomonda, TP1 dan o'tib ketgan
(eskirgan) signal ochilmaydi, stops-level ichidagi TP tashlanadi, lot `lot_for_risk` bilan, `$-SL` BUTUN hajm bo'yicha (`dollar_basis_vol`), `$-TP` e'tiborga olinmaydi, takror tekshiruvi signalga bir marta.
Faqat TP2/TP3 leglari `mt5_trades` ga `no_partial=1` bilan yoziladi.

**Auto-BU (`process_breakeven_and_partial`)**, davriy (`TelegramNotifier._mt5_monitor_loop`): ulangan hisobning kuzatuvdagi bitimlari; pozitsiya yo'q bo'lsa kuzatuvdan o'chadi;
`positions_get()` None → sikl o'tkaziladi. Narx TP1 ga yetsa: `no_partial` leg — faqat SL → kirish (yaxshi SL ga tegilmaydi, "No changes" muvaffaqiyat, xato har siklda qayta uriniladi,
Telegram xabari faqat birinchi xatoda); eski rejim — 50% yopish (min lot sig'sa) + SL → kirish, `tp1_done`.

**Telegram tugmalari:** `mt5_open:` (bitta bitim), `mt5_open_tp:<hash>:<n>` (tanlangan TP), `mt5_open_split:<hash>` (3 ga bo'lib); admin ID lar uchungina; signal ma'lumoti
`pending_trade_signals[hash]` da (yo'q bo'lsa "eskirgan"). TP1 leg kuzatuvga yozilmaydi (o'z TP sida yopiladi).

**PANIC** (`panic_close_all`) hamma pozitsiyani yopadi; `mt5_acc_*` tugmalari hisoblarni boshqaradi (qo'shish, faollashtirish, o'chirish, avto-nusxa).

---

## 9. Telegram interfeysi

- **Kirish:** admin ID lar (`TELEGRAM_CHAT_ID` yoki `settings.telegram.chat_id`) to'liq huquq; boshqalar `users` jadvalida (`status`: PENDING/ACTIVE/BLOCKED; bazadagi `access_mode`: `PUBLIC` — yangi foydalanuvchi darhol ACTIVE, `RESTRICTED` — obuna kerak)
  va obuna (`has_active_subscription`: `expires_at` yoki `LIFETIME`). Matn 4000 belgidan oshsa HTML tegsiz bo'laklanadi (`telegram_text.split_html`); rasm sarlavhasi 1024; 429 `retry_after` kutiladi; token loglarda yashiriladi (`_redact`).
- **Asosiy klaviatura** (`_market_loop` startup): Texnik Tahlil, Fundamental, Jonli SMC Trener, AI Chat Assistant, Scalping AI, Hisobot (Analytics), Sozlamalar, Risk Status, Qo'llanma, Test Signal, PANIC CLOSE ALL, Kanal Analizi;
  Sozlamalar ichida: Statistika (Win-rate), Bugungi Signallar, Oylik P&L, Taymfreym, Sifat, Balans, vaqt zonasi, simvollar, AI provayder/review, MT5 menyusi, obuna, foydalanuvchilar, robotlar.

### 9.1 Doimiy tugma yozuvlari (avtomatik, `utils/telegram.py` va `core/manager.py`)

<!-- AUTO:buttons -->
`Full report`, `⏭ O'tkazdim`, `⏱ Taymfreym`, `⏱ Taymfreym: 15m`, `⏱ Taymfreym: 1h`, `⏱ Taymfreym: 4h`, `⏱ Taymfreym: 5m`, `⚖️ Balans`, `⚖️ Risk Status`, `⚙️ Sifat`, `⚙️ Sozlamalar`, `⚡ Faol Hisob Qilish`, `⚡ Savdo Ochish (0.01 Lot)`, `⚡ Scalping AI`, `⛔ Bloklash`, `✅ Ha, Hammasini O'chirish`, `✅ Ha, o'chirilsin`, `✅ Ha, tekshirib o'qi`, `✅ TP urdi`, `✅ Tasdiqlash`, `✉️ Admin Email`, `✉️ Emailga Yozish`, `✍️ Boshqa Summa Yozish`, `✍️ Matnni Tahrirlash`, `❌ Bekor Qilish`, `❌ Bekor qilish`, `❌ O'chirish`, `❌ Rad etish`, `❌ SL urdi`, `❌ Yo'q, bekor qil`, `❓ Erkin Savol-Javob`, `➕ Qo'shish`, `➕ Robot Yuklash`, `➕ Ruxsat Berish`, `➕ Yangi Alert`, `➕ Yangi Hisob Qo'shish`, `➕ Yangi Tarif Qo'shish`, `🇦🇪 UTC+0 (GMT)`, `🇦🇪 UTC+2 (EET)`, `🇦🇪 UTC+8 (SGT)`, `🇹🇷 UTC+3 (MSK)`, `🇺🇿 UTC+5 (UZT)`, `🌍 Vaqt Zonasi`, `🌐 Barcha Hisoblar`, `🌐 Fundamental`, `🌐 Jonli Misollar`, `🎯 TP1`, `🎯 TP2`, `🎯 TP3`, `👤 A'zolarni Boshqarish`, `👤 Karta Egasi`, `👥 A'zolar Ro'yxati`, `👨‍🏫 Jonli SMC Trener`, `💬 AI Chat Assistant`, `💰 Risk %`, `💰 Risk: 0.5%`, `💰 Risk: 1.0%`, `💰 Risk: 2.0%`, `💰 Risk: 3.0%`, `💰 Risk: 5.0%`, `💳 Karta Raqami`, `💳 Obuna Sozlamalari`, `💵 TP $1 / SL $1`, `💵 TP $2 / SL $1`, `💵 TP $2 / SL $2`, `💵 TP $3 / SL $1.5`, `📁 Terminal Yo'li`, `📁 Terminal Yo'li Kiritish`, `📈 Hisobot (Analytics)`, `📈 Oylik P&L`, `📈 Pro Statistika (30 kun)`, `📊 Ochiq Bitimlar`, `📊 Statistika (Win-rate)`, `📊 Texnik Tahlil`, `📋 Bugungi Signallar`, `📋 Umumiy Holat`, `📖 Kanal Analizi Yo'riqnomasi`, `📖 Qo'llanma`, `📚 Mavzuli Darslar`, `📜 Signal Tarixi`, `📡 Kanal Analizi`, `📢 Signallarni Tarqatish: `, `📸 Chek Yuborish`, `🔄 Qayta Ulanish`, `🔄 Standart Tariflarni Tiklash`, `🔌 Hisobdan Uzish`, `🔌 Hisobga Ulanish`, `🔍 Kanalni Analiz Qilish`, `🔑 .env Sozlash (API ID / Hash)`, `🔑 Login / Parol / Server`, `🔒 Tanlanganlarga (RESTRICTED)`, `🔓 Hammaga Ochiq (PUBLIC)`, `🔔 Price Alert`, `🔗 Admin Link`, `🔗 Havolani O'zgartirish`, `🔙 Asosiy Menyu`, `🔙 Hisob Paneliga`, `🔙 Hisoblar Ro'yxati`, `🔙 Sozlamalarga Qaytish`, `🔙 Tariflarga Qaytish`, `🔴 O'chirish (0%)`, `🔴 O'chirish (SMC TP/SL)`, `🔴 Sifat: 90%`, `🗑 Hammasini O'chir`, `🗑 Hammasini O'chirish`, `🗑 Hisobni O'chirish`, `🗑 Kartani O'chirish`, `🗑 O'chirish`, `🗑 Statistikani tozalash`, `🚨 PANIC CLOSE ALL`, `🚪 Chiqish`, `🟠 Sifat: 75%`, `🟡 Sifat: 50%`, `🟢 Sifat: 30%`, `🤖 Robotlar`, `🧪 Test Signal`, `🪙 Instrumentlar`
<!-- /AUTO:buttons -->

### 9.2 Inline tugma `callback_data` prefikslari (avtomatik; `:` bilan tugasa parametr keladi)

<!-- AUTO:callbacks -->
`ai_`, `alert_add`, `alert_clear`, `alert_list`, `analyze:`, `clear_stats_confirm`, `doc_no_`, `doc_yes_`, `mentor_`, `mentor_exit`, `monthly_pnl`, `mt5_acc_activate:`, `mt5_acc_add`, `mt5_acc_all`, `mt5_acc_autocopy:`, `mt5_acc_bu:`, `mt5_acc_close:`, `mt5_acc_del:`, `mt5_acc_del_ok:`, `mt5_acc_list`, `mt5_acc_path:`, `mt5_acc_pos:`, `mt5_acc_pro:`, `mt5_acc_view:`, `mt5_bu:`, `mt5_close:`, `mt5_dtpsl:`, `mt5_dtpsl_custom`, `mt5_max_pos:`, `mt5_open:`, `mt5_open_split:`, `mt5_open_tp:`, `mt5_poslim:`, `mt5_tot_dd:`, `mt5_wk_dd:`, `pay_no:`, `pay_ok:`, `qual_menu`, `risk_`, `risk_menu`, `rob_close_pos:`, `rob_del:`, `rob_logs:`, `rob_start:`, `rob_stat:`, `rob_stop:`, `rob_toggle:`, `set_balance_menu`, `setqual_`, `sig_skip:`, `sig_sl:`, `sig_tp:`, `signal_history`, `stat_winrate`, `sub_cfg:`, `sub_contact_email`, `sub_menu`, `sub_no:`, `sub_ok:`, `sub_plan:`, `sub_plan_add`, `sub_plan_del:`, `sub_plan_edit:`, `sub_plan_reset`, `sub_send_receipt`, `sym_add`, `sym_del:`, `sym_list`, `sym_rem`, `tf_`, `tf_menu`, `today_signals`, `toggle_ai_provider`, `toggle_ai_review`, `tz_menu`, `tz_set:`, `um_del:`, `um_del_all_ask`, `um_del_all_confirm`, `um_del_cancel`
<!-- /AUTO:callbacks -->

---

## 10. Invariantlar (buzilmasligi shart)

To'liq ro'yxat — `ARCHITECTURE.md` §7. Eng muhimlari:

1. Hajm hech qachon rejalashtirilgan riskdan oshmaydi: lot **pastga** yaxlitlanadi; minimal lot sig'masa savdo ochilmaydi (signalda ogohlantirish).
2. SL siz savdo ochilmaydi (`open_trade`, `open_trade_all_accounts`, split).
3. Sirlar (token, kalit, parol) kodda va logda yo'q; `.env` git ga kirmaydi; robot jarayonlari sirlarni meros qilmaydi.
4. Pivot `swing_len` sham keyin tasdiqlanadi va qayta chizilmaydi; pivot yo'q = daraja `None`; BOS faqat yangi sinishda.
5. Signal tartibi: yangilik → kitob darvozalari → psixologiya → `SignalGate` → AI. AI xatosi rad emas.
6. Virtual natija: sham high/low; bir shamda SL va TP1 → LOSS. MT5 dagi haqiqiy yopilish virtual natijadan ustun; bir MT5 pozitsiya bitta signalga.
7. `XAU/USD` ma'lumoti `GC=F` dan. `4h` = `1h` resample. Yahoo so'rovlari ≤ 2 parallel.
8. `mt5_trades` kaliti `(login, ticket)`; monitor faqat ulangan hisobni ko'radi; `positions_get() is None` kuzatuvni o'chirmaydi.
9. Kill-switch latch: faqat qo'lda ochiladi; ogohlantirish yo'qolmaydi (navbat zaxirasi), davr (kun/hafta) uchun bir marta.
10. Holat fayllari atomik yoziladi; DB so'rovlari parametrlangan; `/webhook` faqat `WEBHOOK_SECRET` bilan, 300 s dan eski yoki noto'g'ri tomonli signal rad.
11. Dashboard: parol faqat env/`web.password` dan; statik fayllar login bilan; grafik nomi `[A-Za-z0-9_-]{1,40}`; AI matni `textContent` bilan.
12. Natija faqat `PENDING` signalga yoziladi (ikki marta yozilmaydi).

---

## 11. Noldan tiklash tartibi (TDD)

Har bosqich: avval test (qizil) → kod (yashil) → refaktor. Bosqich tugamaguncha keyingisiga o'tma.

| # | Bosqich | Modullar | Qabul sharti |
|---|---|---|---|
| 1 | Poydevor | `utils/persistence`, `utils/database` (jadvallar 5-bo'lim), `utils/telegram_text` | Baza migratsiyasi ikki marta ishga tushsa ham xatosiz; atomik yozuv |
| 2 | Sof hisob-kitoblar | `lot_sizing`, `position_sizer`, `spread_guard`, `risk_guard`, `outcome`, `signal_gate`, `timeframes` | 7.4–7.7 formulalar, chegara holatlari (NaN, 0, manfiy) |
| 3 | SMC mantiq | `core/patterns`, `core/smc_tools`, `core/indicator`, `utils/smc_fibo_patterns`, `utils/smc_sessions` | 7.1–7.3; BUY/SELL ko'zgu simmetriyasi; pivot qayta chizilmaydi |
| 4 | Ma'lumot | `utils/exchange` (soxta yfinance bilan), `core/watcher` | Throttle, qayta urinish, `period_for`, `drop_unclosed` |
| 5 | Intizom darvozalari | `sessions`, `discipline`, `psychology_guard`, `news`, `webhook_guard`, `webhook_queue` | 7.7; filtr o'chiq = hech narsa bloklanmaydi |
| 6 | MT5 | `utils/mt5_client` (soxta `MetaTrader5` moduli bilan), `signal_reconcile`, `risk_settings` | 8-bo'lim; ko'p hisob; TP-split; kill-switch latch |
| 7 | Menejer | `core/manager` | Takror, xabar, avto-savdo, tugmalar |
| 8 | Telegram | `utils/telegram` | 9-bo'lim; admin-only tugmalar; bo'laklash; token yashirin |
| 9 | Orkestrator | `bot.py` | 6-bo'lim; darvoza tartibi; panic; monitor + reconcile |
| 10 | Qo'shimchalar | dashboard, AI (`ai_engine`, `rag_engine`), soya jurnal, backtest, skriptlar, watchdog | Dashboard xavfsizligi (10.11) |
| 11 | Tekshiruv | `pytest -q` | Hamma yashil; `python scripts/genetic_index.py` — hujjat mos |

Test fayllari (har biri nechta test borligi bilan; bajariladigan spetsifikatsiya), avtomatik:

<!-- AUTO:tests -->
```text
test_admin_errors.py (8)
test_ai_book_context.py (4)
test_ai_buttons_logic.py (4)
test_ai_engine.py (4)
test_ai_engine_retry_tdd.py (1)
test_ai_key_rotation_tdd.py (2)
test_ai_switching.py (19)
test_ai_verdict.py (7)
test_ai_visual_evaluation_tdd.py (1)
test_all_buttons_tdd.py (26)
test_analytics.py (2)
test_async_integrity.py (1)
test_async_integrity_tdd.py (5)
test_backtest_r.py (54)
test_backtest_r_cli.py (21)
test_book_mt5_sl.py (3)
test_bot_book_gates.py (20)
test_bot_imports_clean.py (2)
test_bot_pipeline.py (18)
test_bot_reconcile.py (9)
test_buttons_logic.py (5)
test_chart_generator.py (1)
test_chat_symbol_detection.py (4)
test_checklist.py (13)
test_collection_safety_tdd.py (3)
test_config_link.py (1)
test_conftest_isolation.py (2)
test_core_logic.py (4)
test_d3_v275_port.py (161)
test_d4_1_session_tag.py (9)
test_d4_v276_port.py (97)
test_dashboard.py (1)
test_dashboard_chart_frame.py (2)
test_dashboard_full.py (3)
test_dashboard_security.py (18)
test_database.py (4)
test_database_integrity.py (12)
test_discipline.py (32)
test_docx_convert.py (1)
test_enterprise_stabilization_tdd.py (3)
test_exchange.py (1)
test_exchange_cache.py (13)
test_exchange_capacity_tdd.py (2)
test_exchange_period.py (13)
test_exchange_stability_tdd.py (2)
test_exchange_throttle.py (7)
test_fatal_error_prevention.py (2)
test_file_reading_tdd.py (4)
test_formatting_safety_tdd.py (3)
test_fundamental_symbol_detection.py (10)
test_genetic_code.py (24)
test_genetic_guard.py (8)
test_genetic_optimizer.py (3)
test_gui_wiring.py (5)
test_html_safety_tdd.py (1)
test_indicator_book_rules.py (28)
test_indicator_pivots.py (10)
test_indicator_quant.py (6)
test_install_check.py (27)
test_journal.py (17)
test_kb_check.py (12)
test_launcher_path.py (8)
test_logic.py (2)
test_lot_sizing.py (11)
test_manager.py (1)
test_manager_risk_flow.py (12)
test_message_chunking.py (1)
test_monitor_loop.py (1)
test_mt5_client_guard.py (26)
test_mt5_closed_positions.py (5)
test_mt5_history_window.py (7)
test_mt5_risk_guards.py (18)
test_mt5_signal.py (1)
test_mt5_spread_check.py (5)
test_mt5_stats.py (24)
test_mtf_timeframes.py (12)
test_multi_account_trades.py (32)
test_news.py (4)
test_news_blocking.py (17)
test_ocr_fallback.py (18)
test_outcome_hilo.py (17)
test_page_rendering_tdd.py (2)
test_patterns.py (22)
test_persistence.py (5)
test_persistence_atomic.py (3)
test_position_sizer.py (10)
test_position_sizer_crypto_units.py (6)
test_position_sizer_jpy.py (7)
test_position_sizer_risk.py (11)
test_position_sizer_usd_quote.py (12)
test_price_alert_cross.py (10)
test_pytest_ini.py (2)
test_rag_engine.py (4)
test_rag_ocr_integration.py (10)
test_rag_search_fast.py (5)
test_requirements_file_valid.py (2)
test_requirements_sync.py (47)
test_risk_guard.py (20)
test_risk_policy.py (12)
test_risk_settings.py (10)
test_robot_manager_safety.py (5)
test_scan_parallel.py (11)
test_sessions.py (22)
test_shadow_journal_closes_connections.py (3)
test_signal_delivery.py (1)
test_signal_flow_tdd.py (8)
test_signal_gate.py (8)
test_signal_reconcile.py (23)
test_signal_reconcile_db.py (7)
test_smc_books_compliance.py (5)
test_smc_tools.py (40)
test_sms.py (1)
test_spread_guard.py (12)
test_symbol_accuracy_tdd.py (3)
test_telegram_buttons.py (44)
test_telegram_buttons_extra.py (17)
test_telegram_examples_fake.py (1)
test_telegram_multi_account.py (4)
test_telegram_send.py (13)
test_telegram_text.py (11)
test_telegram_tp_buttons.py (13)
test_tg_session_perms.py (3)
test_tp_split.py (21)
test_tradingview.py (1)
test_ultimate_titan.py (5)
test_user_management.py (35)
test_visualization_safety_tdd.py (1)
test_watcher.py (1)
test_webhook_ai.py (4)
test_webhook_guard.py (23)
test_webhook_queue.py (7)
test_websocket_client.py (1)
test_word_plan_compliance.py (219)
```
<!-- /AUTO:tests -->

---

## 12. Tekshirib bo'lmaydigan joylar va ma'lum holatlar

- **Sandboxda tekshirilmaydi:** MetaTrader5 (haqiqiy terminal, broker server soati, `order_send`), Telegram (tugmalar, rasm), Yahoo (tarmoq tezligi), Gemini/Claude javoblari, Windows GUI (admin/mijoz ilovalari, Kivy APK).
  Testlar bularni soxta obyektlar bilan qamraydi; real muhitda avto-savdoni avval demo hisobda va `mt5_auto_trade = OFF` bilan sinang.
- **Ma'lum:** `_news_loop` (fundamental yangilik ogohlantirishi) `bot.py` da bor, lekin `run()` da ishga tushirilmaydi; yangilik **bloki** (`NewsWatcher.blocking_events`) esa signal oqimida ishlaydi.
- **Ma'lum:** signal ro'yxatidagi vaqt (`Bugungi Signallar`) UTC da ko'rsatiladi (UZT = UTC+5).
- **Ma'lum:** MT5 da minimal lot riskdan oshgani uchun ochilmagan signallar `PENDING` qoladi va faqat virtual monitor natijasi (yoki 12/48 soat) bilan yopiladi.
- **Foyda kafolati yo'q.** Bu hujjat va kod signal topish hamda risk himoyasi qoidalarini beradi, natijani emas.
