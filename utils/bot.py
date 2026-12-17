from pathlib import Path
import os, asyncio, threading, logging, yaml, warnings, json, sys, time

import pandas as pd

# ✅ CCXT Marshmallow xatosini to'g'irlash (Windows Bug Fix)
try:
    import marshmallow
    sys.modules['ccxt.marshmallow'] = marshmallow
except ImportError:
    pass

from datetime import datetime, timezone, timedelta
from core.genetic_optimizer import GeneticStrategyOptimizer
from dotenv import load_dotenv
from utils.persistence import load_state, save_state, load_extras, save_extras
from utils.exchange import ExchangeClient
from utils.telegram import TelegramNotifier
from utils.chart_generator import generate_chart_buffer
from utils.database import DatabaseManager       # ✅ #2,4: DB integratsiya
from core.watcher import MarketWatcher           # ✅ #3: MTF Guard
from core.manager import TradeManager
from utils.news import NewsWatcher
from utils.rag_engine import RAGEngine
from utils.web_search import web_search
from utils.signal_gate import SignalGate
from utils import webhook_queue
from utils.webhook_guard import validate_signal, is_stale, WebhookError
from utils.ai_engine import parse_verdict
from utils.optimizer_guard import decide_min_quality, update_yaml_key
from utils.outcome import bars_needed, bars_since, evaluate_outcome
from utils import signal_reconcile
from utils import shadow_journal
from utils.smc_sessions import current_session

warnings.filterwarnings("ignore")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class GeminiBot:
    def __init__(self):
        with open('config/settings.yaml', 'r') as f: self.cfg = yaml.safe_load(f)
        
        # API kalitlarini yig'ish ( .env VA config dan)
        load_dotenv()
        env_keys = os.getenv('GEMINI_API_KEY', '')
        
        # settings.yaml dagi kalitlarni ham o'qish (agar bo'lsa)
        self.api_keys = []
        raw_keys = self.cfg.get('gemini_ai', {}).get('api_keys', [])
        if isinstance(raw_keys, list): self.api_keys.extend(raw_keys)
        
        # .env dagi kalitlarni qo'shish (vergul bilan ajratilgan)
        if env_keys:
            self.api_keys.extend([k.strip() for k in env_keys.split(',') if len(k.strip()) > 20])
        
        self.api_keys = list(set(self.api_keys)) # Dublikatlarni olib tashlash
        
        # MUHIM: Kalitlarni config ichiga joylaymiz, chunki TelegramNotifier undan o'qiydi
        if 'gemini_ai' not in self.cfg: self.cfg['gemini_ai'] = {}
        self.cfg['gemini_ai']['api_keys'] = self.api_keys
        
        print(f"[AUTH] Gemini API kalitlari yuklandi: {len(self.api_keys)} ta")
        if len(self.api_keys) == 0:
            print("[WARNING] Hech qanday API kalit topilmadi! .env faylini tekshiring.")
        
        self.bot_token = self.cfg.get('telegram', {}).get('bot_token') or os.getenv('TELEGRAM_BOT_TOKEN')
        self.cfg['telegram']['bot_token'] = self.bot_token
        
        # Xotirani yuklash (Memory Persistence)
        saved = load_state()
        self.bot_state = saved if saved else {
            'symbols': {},
            'terminal': {'balance': 5000.0}, 'ai_requests': [], 'loss_streak': 0
        }
        
        # Yangi simvollarni xotiraga qo'shish (Sinxronizatsiya)
        for s in self.cfg['symbols']:
            if s not in self.bot_state['symbols']:
                self.bot_state['symbols'][s] = {'price': 0.0}

        # Restart da eski navbatni tozalash (dublikat xabarlar oldini olish)
        self.bot_state['ai_requests'] = []
        save_state(self.bot_state)

        self.lock = threading.Lock()
        print("INFO: Telegram modulli yuklanmoqda...")
        self.telegram = TelegramNotifier(self.cfg, self.lock)
        print("OK: Telegram tayyor.")

        print("INFO: Birja (Exchange) yuklanmoqda...")
        self.exchange = ExchangeClient(self.cfg)
        print("OK: Birja tayyor.")

        print("INFO: Ma'lumotlar bazasi yuklanmoqda...")
        self.db = DatabaseManager()
        print("OK: Baza tayyor.")

        print("INFO: Market Watcher yuklanmoqda...")
        self.watcher = MarketWatcher(self.cfg, self.exchange)
        print("OK: Watcher tayyor.")

        print("INFO: News Watcher yuklanmoqda...")
        self.news = NewsWatcher(self.cfg)
        print("OK: News tayyor.")

        print("INFO: Trade Manager yuklanmoqda...")
        self.trades = TradeManager(self.cfg, self.db, self.telegram)
        
        # 🧬 Genetik Kod: Ongli rivojlanish moduli
        self.optimizer = GeneticStrategyOptimizer(population_size=10)
        self.last_evolution = datetime.now()
        self.signal_gate = SignalGate(self._signal_cooldown_window())
        
        self.trades.loss_streak = self.bot_state.get('loss_streak', 0)
        print("OK: Trade Manager tayyor.")

        # ✅ Deploy tayyorligi: Restart'dan omon qaladigan extras yuklash
        extras = load_extras()
        self.telegram.price_alerts   = extras['price_alerts']
        self.telegram.onboarding_done = extras['onboarding_done']
        # dedup_cache ni manager ga ham qaytarish (str key, restart'dan keyin saqlanadi)
        for h, ts_str in extras['dedup_cache'].items():
            try:
                self.trades._sent_signals[h] = datetime.fromisoformat(ts_str).replace(tzinfo=timezone.utc)
            except Exception:
                pass
        # 📚 Bilim Bazasi va RAG ulanishi
        self.rag = RAGEngine(api_keys=self.api_keys)
        self.telegram.ai.rag = self.rag
        self.kb_files = self._get_kb_files()
        
        print(f"[EXTRAS] Yuklandi: {len(self.telegram.price_alerts)} alert user, "
              f"{len(self.trades._sent_signals)} dedup entry")


    def _get_kb_files(self):
        """bilim_bazasi papkasidagi fayllar ro'yxatini olish"""
        kb_path = 'bilim_bazasi'
        if not os.path.exists(kb_path):
            os.makedirs(kb_path)
            return []
        return [f for f in os.listdir(kb_path) if os.path.isfile(os.path.join(kb_path, f))]


    async def _handle_ai(self, req):
        uid = req.get('chat_id'); s = req.get('symbol', 'XAU/USD'); t = req.get('type', 'technical')
        p = self.bot_state['symbols'].get(s, {}).get('price', 0)
        
        # Narx 0 yoki yo'q bo'lsa — real vaqtda yfinance orqali olish (fundamental, chat uchun)
        if p == 0 and s not in ('SMC', 'ALL', 'DXY', 'NASDAQ', 'S&P500'):
            try:
                from utils.price_fetcher import get_current_price
                import asyncio as _asyncio
                price_str = await _asyncio.get_event_loop().run_in_executor(None, get_current_price, s)
                # "Hozirgi vaqtda XAU/USD narxi: 2340.50 USD." dan raqamni ajratib olamiz
                import re as _re
                nums = _re.findall(r'[\d,]+\.?\d*', price_str.replace(',', ''))
                if nums:
                    p = float(nums[0])
            except Exception as _pe:
                logger.warning(f"Price fetch fallback error ({s}): {_pe}")
        img = req.get('image')
        
        # Avtomatik Chart generatsiyasi va Kontekst yig'ish
        if t in ['technical', 'scalping', 'chat', 'mentor_qa', 'fundamental', 'mentor_lessons', 'mentor_live_examples'] and s not in ('SMC', 'ALL'):
            try:
                df = await self.exchange.fetch_ohlcv(s, '1h', limit=100) # Oxirgi 100 soat (4 kun)
                if df is not None and not df.empty:
                    if not img and t in ['technical', 'scalping']:
                        img = await generate_chart_buffer(df)
                    # AI tahlili uchun narxlarni ham matn ko'rinishida qo'shamiz
                    ohlc_text = df.tail(48).to_string()
                    print(f"[DEBUG] {s} uchun OHLC jadvali AI promptiga muvaffaqiyatli qo'shildi ({len(ohlc_text)} bayt)")
                    req['text'] = f"{req.get('text', '')}\n\n[SISTEMA MA'LUMOTI: Hozirgi sana va vaqt: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}. Foydalanuvchi taqdim etgan signal natijasini aniqlashingiz uchun, men sizga {s} ning oxirgi 48 soatlik haqiqiy narxlarini (OHLC 1H) taqdim etaman. Ushu ma'lumotlarga qarab xulosa qiling. 'Menda narxlar yo'q' yoki 'kelajakni bilmayman' deb aytishingiz qat'iyan taqiqlanadi, chunki narxlar mana shu yerda keltirilgan!]\n\nNARXLAR JADVALI (OHLC):\n{ohlc_text}"
            except Exception as e:
                logger.error(f"DEBUG: Avto-chart xatosi: {e}")

        if uid:
            await self.telegram.send_action(uid, "upload_photo" if img else "typing")

        news_context = ""
        web_context = ""

        if t == 'analytics':
            from utils.analytics import generate_trade_report
            with self.lock:
                report_data = generate_trade_report(self.bot_state)
            prompt_text = report_data
        else:
            # ✅ Fundamental tahlil uchun real yangiliklar kontekstini yig'ish
            if t == 'fundamental':
                try:
                    # news_watcher dan oxirgi yangiliklarni olish
                    upcoming = await self.news.check_upcoming_news()
                    if upcoming:
                        news_context = "\nYAQIN ORADAGI YANGILIKLAR (REAL-TIME):\n" + "\n".join([f"- {n['event']} ({n['country']}) - {n['date']}" for n in upcoming])
                except Exception as e:
                    logger.warning(f"AI news context error: {e}")

        # 🌐 INTERNET QIDIRUVI — Chat, Fundamental va Mentor uchun real vaqt konteksti
        if t in ['chat', 'fundamental', 'mentor_lessons', 'mentor_qa', 'mentor_live_examples']:
            try:
                # Qidiruv so'rovini tuzish
                if t == 'fundamental':
                    search_q = f"{s} fundamental analysis forex news 2026"
                elif t == 'chat':
                    user_text_q = req.get('text', '')
                    search_q = user_text_q[:100] if user_text_q else f"{s} market news"
                else:  # mentor
                    search_q = req.get('text', '')[:100] or "SMC Smart Money Concepts trading 2026"
                
                loop = asyncio.get_event_loop()
                web_context = await loop.run_in_executor(None, web_search, search_q, 3)
                if web_context:
                    print(f"[WEB] '{search_q[:60]}' uchun internet natijasi olindi.")
            except Exception as ws_err:
                print(f"[WEB] Qidiruv xatosi: {ws_err}")

        # Check if OHLC data was actually added to req['text']
        has_ohlc = "NARXLAR JADVALI (OHLC):" in req.get('text', '')

        prompts = {
            'analytics':   f"{prompt_text if t=='analytics' else ''}",
            'technical':   f"Instrument: {s} | Joriy narx: {p}\n{req.get('text', '')}\nMana oxirgi 100 ta sham charti. SMC metodikasi asosida TO'LIQ texnik tahlil ber. Grafikdagi zonalarni va OHLC ma'lumotlarini izohla.",
            'scalping':    f"Instrument: {s} | Joriy narx: {p}\n{req.get('text', '')}\nMana oxirgi 100 ta sham charti. M5/M15 uchun tezkor scalping kirish rejasini ber.",
            'fundamental': f"Instrument: {s} | Joriy narx: {p}\nSavol/Mavzu: {req.get('text', '')}{news_context}\n{web_context}\nFAQAT makro drayverlar (DXY, FED, yangiliklar) asosida fundamental tahlil qil. SMC aytma. Hozirgi sana {datetime.now().strftime('%Y-%m-%d %H:%M')}, ma'lumotlar real vaqtdagidir.",
            'chat':        f"[SISTEMA: Hozirgi vaqt: {datetime.now().strftime('%Y-%m-%d %H:%M')}]." + 
                           ("\nDIQQAT: Matn oxirida berilgan OHLC narxlar jadvalidan to'liq foydalaning va signal qanday yakun topganini hisoblab bering.\n\n" if has_ohlc else "\n\n") + 
                           (f"{web_context}\n\n" if web_context else "") + f"{req.get('text', '')}" + 
                           (" [Rasm yuborildi — SMC tahlil qil. BOS, CHoCH, OB va FVG darajalarini qidir. Kirish va risk-menejment bo'yicha maslahat ber.]" if img else ""),
            'mentor_lessons':       f"[SISTEMA: Hozirgi vaqt: {datetime.now().strftime('%Y-%m-%d %H:%M')}].\n" + (f"{web_context}\n\n" if web_context else "") + f"{req.get('text', '')}",
            'mentor_qa':            f"[SISTEMA: Hozirgi vaqt: {datetime.now().strftime('%Y-%m-%d %H:%M')}]." + 
                           ("\nDIQQAT: Matn oxirida berilgan OHLC narxlar jadvalidan foydalanib xulosa qiling.\n\n" if has_ohlc else "\n\n") + 
                           (f"{web_context}\n\n" if web_context else "") + f"{req.get('text', '')}" + 
                           (" [Rasm yuborilgan bo'lsa SMC tahlil qil]" if img else ""),
            'mentor_live_examples': f"[SISTEMA: Hozirgi vaqt: {datetime.now().strftime('%Y-%m-%d %H:%M')}].\n" + (f"{web_context}\n\n" if web_context else "") + f"{req.get('text', '')}"
        }
        prompt = prompts.get(t, prompts['technical'])

        # Exponential Backoff: 503/429 bo'lsa 3 marta qayta urinish
        max_retries = 3
        res = "" # Bo'sh qoldiramiz
        
        for attempt in range(max_retries):
            try:
                # Debug log: Bog'liqlikni tekshirish uchun
                logger.info(f"[AI-DEBUG] Request for {s}: context={t}, image_present={img is not None}, data_len={len(req.get('text',''))}")
                
                res = await self.telegram.get_ai_analysis(prompt, uid, context=t, image_data=img)
                
                # Agar AI javobi xato haqida bo'lsa (leaked key kabi), qayta urinib o'tirmaymiz
                if "❌ XATO" in res or "❌ API" in res:
                    break 

                # Agar AI Draft qaytarsa va bu oxirgi urinish bo'lmasa, qayta urinishni chaqiramiz
                if "DRAFT" in res and attempt < max_retries - 1:
                    raise Exception("429 API Band (Draft qaytdi)")
                    
                break  # Muvaffaqiyatli — to'xtaymiz
            except Exception as e:
                err = str(e)
                if "503" in err or "429" in err:
                    wait = (attempt + 1) * 3
                    logger.warning(f"AI Busy. Attempt {attempt+1}/{max_retries}. Wait {wait}s...")
                    await asyncio.sleep(wait)
                    res = f"⚠️ Server hozircha band (Attempts: {attempt+1})"
                else:
                    res = f"❌ AI Tizim Xatoligi: {err[:150]}"
                    break
        
        if not res:
            res = "⚠️ AI tizimiga ulanib bo'lmadi. Kalitlarni tekshiring."
        elif "429" in str(res) or "Rate limit" in str(res):
            # Sprint 2 #2: 429 limitini treyderni xabardor qilish
            res = "⚠️ <b>Gemini API limit to'lib qoldi!</b>\n\n1-2 daqiqada qayta yuboring.\n<i>Sabab: Bir vaqtda ko'p so'rov yuborildi.</i>"

        # ✅ #4: AI chat tarixini DB ga saqlash
        if t == 'chat' and uid:
            user_msg = req.get('text', '')
            if user_msg:
                self.db.add_chat_message(uid, 'user', user_msg)

        # ✅ Xatolik oldini olish: HTML parser xatosi (Telegram) bermasligi uchun
        if res and '❌' not in res:
            # Telegram HTML qoidalari: &, <, > belgilari escape qilinishi shart
            res = res.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

        # Web Dashboard so'rovi yoki Telegram tahlilini HTML oynaga ham saqlash
        try:
            safe_key = self._sanitize_sym(s)
            chart_url = None
            if img:
                raw_img = img.getvalue() if hasattr(img, "getvalue") else bytes(img)
                if raw_img:
                    charts_dir = Path("static/charts")
                    charts_dir.mkdir(parents=True, exist_ok=True)
                    cfile = charts_dir / f"{safe_key}.png"
                    tfile = charts_dir / f"{safe_key}.png.tmp"
                    tfile.write_bytes(raw_img)
                    tfile.replace(cfile)
                    chart_url = f"/api/chart/{safe_key}?t={int(datetime.now(timezone.utc).timestamp())}"
            with self.lock:
                sym_entry = self.bot_state.setdefault("symbols", {}).setdefault(s, {})
                if chart_url:
                    sym_entry["chart_url"] = chart_url
                sym_entry["ai_reason"] = res
                sym_entry["last_analysis_time"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                save_state(self.bot_state)
        except Exception as _dash_err:
            logger.warning("Dashboard AI state update error: %s", _dash_err)

        if uid:
            await self.telegram.send(f"🤖 <b>AI {t.upper()} TAHLILI ({s}):</b>\n\n{res}", cid=uid)
            if t == 'chat' and res and '❌' not in res:
                self.db.add_chat_message(uid, 'assistant', res[:500])
        elif getattr(self.telegram, "admins", None):
            # Dashboarddan so'ralganda asosiy adminga ham yuborish
            admin_cid = next(iter(self.telegram.admins), None)
            if admin_cid:
                await self.telegram.send(f"🌐 <b>[Dashboard] AI {t.upper()} ({s}):</b>\n\n{res}", cid=admin_cid)

    async def _ai_loop(self):
        """AI so'rovlarini qayta ishlash loopi"""
        MAX_QUEUE = 50  # Sprint 2 #3: Memory leak himoyasi
        while True:
            reqs = []
            with self.lock:
                if self.bot_state.get('ai_requests'):
                    # Eski so'rovlarni tozalash (MAX_QUEUE dan oshsa)
                    if len(self.bot_state['ai_requests']) > MAX_QUEUE:
                        dropped = len(self.bot_state['ai_requests']) - MAX_QUEUE
                        self.bot_state['ai_requests'] = self.bot_state['ai_requests'][-MAX_QUEUE:]
                        logger.warning(f"[MEMORY] ai_requests tozalandi: {dropped} ta eski so'rov o'chirildi")
                    reqs = self.bot_state['ai_requests']
                    self.bot_state['ai_requests'] = []
            
            for i, r in enumerate(reqs):
                try: await self._handle_ai(r)
                except Exception as e: logger.error(f"AI Handle error: {e}")
                # Ketma-ket so'rovlar orasida 3 soniya kutish (Rate limit oldini olish)
                if i < len(reqs) - 1:
                    await asyncio.sleep(3)
            
            await asyncio.sleep(2)
    async def _process_pending_signals(self, symbol, df):
        """Ochiq qolgan signallarni jonli tahlil qilish (Timeout va Breakeven)"""
        pending = self.db.get_pending_signals()
        # p = (id, symbol, direction, entry, sl, tp1, timestamp)
        now = datetime.now(timezone.utc)
        curr_p = float(df['close'].iloc[-1])
        
        for p in pending:
            p_id, p_sym, p_dir, p_entry, p_sl, p_tp1, p_time_str = p
            if p_sym != symbol:
                continue
                
            try:
                # SQLite timestamp ni datetime ga o'girish (u UTC da saqlanadi odatda, yoki naive local)
                try:
                    p_time = datetime.strptime(p_time_str, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
                except ValueError:
                    try:
                        p_time = datetime.strptime(p_time_str, '%Y-%m-%d %H:%M').replace(tzinfo=timezone.utc)
                    except ValueError:
                        # Fallback parsing
                        p_time = datetime.fromisoformat(p_time_str).replace(tzinfo=timezone.utc)
            except Exception as e:
                print(f"Baza vaqti parsing xatosi (signal {p_id}): {e}")
                continue

            elapsed_hours = (now - p_time).total_seconds() / 3600
            
            # 1. Breakeven & Win Check (Juda soddalashtirilgan jonli check)
            # Aslida CCXT orqali oxirgi N sham high/low qaralishi kerak, lekin jonli ishlayotganda hozirgi narx yetarli
            if p_sl is None or p_tp1 is None:
                self.db.update_signal_result(p_id, 'IGNORED (OLD)')
                continue

            is_win = False
            is_loss = False
            if p_dir == 'BUY':
                if curr_p >= p_tp1: is_win = True
                elif curr_p <= p_sl: is_loss = True
            else:
                if curr_p <= p_tp1: is_win = True
                elif curr_p >= p_sl: is_loss = True

            if is_win:
                msg = f"✅ <b>TARGET REACHED!</b>\n\n🎯 {p_sym} signali TP1 ga yetib keldi.\n👉 <i>Maslahat: SL ni kirish narxiga (Zararsizlikka) ko'chiring yoki qisman yoping!</i>"
                await self.telegram.send(msg)
                self.db.update_signal_result(p_id, 'WIN')
                continue
            elif is_loss:
                # Agar SL urilgan bo'lsa, xabar jo'natmasak ham mayli, asabiylashmasligi uchun. Yoki yuboramiz.
                self.db.update_signal_result(p_id, 'LOSS')
                continue

            # 2. Timeout (48 soatdan oshgan eski signallarni spamsiz EXPIRED qilish)
            if elapsed_hours >= 48.0:
                self.db.update_signal_result(p_id, 'EXPIRED')
                continue

            # 12 - 48 soat oralig'idagi signallar: har bir simbol uchun bitta xabar (spam yo'q)
            if elapsed_hours >= 12.0:
                if not hasattr(self, '_timeout_alerted_syms'):
                    self._timeout_alerted_syms = {}
                last_t = self._timeout_alerted_syms.get(p_sym, 0)
                if time.time() - last_t < 3600:
                    self.db.update_signal_result(p_id, 'TIMEOUT')
                    continue
                self._timeout_alerted_syms[p_sym] = time.time()

                pnl = curr_p - p_entry if p_dir == 'BUY' else p_entry - curr_p
                pnl_perc = (pnl / p_entry) * 100 if p_entry else 0.0
                quote_currency = p_sym.split('/')[-1] if '/' in p_sym else 'USDT'
                if pnl > 0:
                    status_text = f"+{pnl_perc:.2f}% (+{pnl:.4f} {quote_currency} Narx Farqi) (Plyusda)"
                elif pnl < 0:
                    status_text = f"-{abs(pnl_perc):.2f}% (-{abs(pnl):.4f} {quote_currency} Narx Farqi) (Minusda)"
                else:
                    status_text = f"0.00% (0.0000 {quote_currency} Narx Farqi) (Fletda)"
                
                msg = (
                    f"⏳ <b>TIMEOUT ALERT (12 soat)</b>\n\n"
                    f"⚠️ {p_sym} signali uzoq vaqt fletda (Range) qolib ketdi.\n"
                    f"📊 Hozirgi holat: {status_text}\n\n"
                    f"💡 <i>Prop-Trading qoidalari asosida kapitalni (marginni) himoya qilish uchun pozitsiyani hozirgi narxda yopishingiz tavsiya qilinadi!</i>"
                )
                await self.telegram.send(msg)
                self.db.update_signal_result(p_id, 'TIMEOUT')

    async def _market_loop(self):
        # Startup Message
        now_utc = datetime.now(timezone.utc)
        now_uzb = now_utc + timedelta(hours=5)
        
        start_msg = (
            "🚀 <b>GEMINI SMC TITAN V27 — Ishga tushdi</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 Instrumentlar: {', '.join(self.cfg['symbols'])}\n"
            f"⏱️ Timeframe: {self.cfg.get('timeframe', '15m')}\n"
            f"🕐 Vaqt (UTC): {now_utc.strftime('%d.%m.%Y %H:%M')}\n"
            f"🇺🇿 Vaqt (UZB): {now_uzb.strftime('%d.%m.%Y %H:%M')}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Signal kutilmoqda..."
        )
        
        # Klaviaturani startup xabari bilan yuborish
        main_kb = {'keyboard': [
            [{'text': "\U0001F4CA Texnik Tahlil"}, {'text': "\U0001F310 Fundamental"}],
            [{'text': "\U0001F468\u200D\U0001F3EB Jonli SMC Trener"}, {'text': "\U0001F4AC AI Chat Assistant"}],
            [{'text': "\u26A1 Scalping AI"}, {'text': "\U0001F4C8 Hisobot (Analytics)"}],
            [{'text': "\u2699\uFE0F Sozlamalar"}, {'text': "\u2696\uFE0F Risk Status"}],
            [{'text': "\U0001F4D6 Qo'llanma"}, {'text': "\U0001F9EA Test Signal"}],
            [{'text': "\U0001F6A8 PANIC CLOSE ALL"}, {'text': "\U0001F4E1 Kanal Analizi"}]
        ], 'resize_keyboard': True}
        
        # ✅ Watchdog uchun darhol heartbeat yozish
        try:
            with open('data/heartbeat.txt', 'w') as f: f.write(str(time.time()))
        except: pass

        await self.telegram.send(start_msg, kb=json.dumps(main_kb))
        
        print("Titan V27.2 A+ MASTER ENGINE IS LIVE!")
        
        while True:
            # ✅ Panic Mode Check (Sprint 4)
            if self.bot_state.get('panic_request'):
                await asyncio.sleep(10)
                continue
            # ✅ #1: Telegramdan o'zgargan sozlamalarni har bir siklda qayta yuklash
            try:
                with open('config/settings.yaml', 'r') as f:
                    new_cfg = yaml.safe_load(f)
                    if new_cfg:
                        self.cfg = new_cfg
                        # Skaner va savdo menejerini ham yangilash
                        self.watcher.cfg = new_cfg
                        self.trades.cfg = new_cfg
                        
                        # ✅ Xotirani (bot_state) yangi simvollar bilan sinxronlash
                        with self.lock:
                            for s in self.cfg['symbols']:
                                if s not in self.bot_state['symbols']:
                                    self.bot_state['symbols'][s] = {'price': 0.0}
            except Exception as e:
                print(f"DEBUG: Sozlamalarni yangilashda xato: {e}")

            # ✅ Yangiliklarni tekshirish (High Impact)
            try:
                upcoming_news = await self.news.check_upcoming_news()
                for news in upcoming_news:
                    news_msg = self.news.format_news_alert(news)
                    await self.telegram.send(news_msg)
                    for u_cid in self.telegram.get_active_user_ids():
                        try:
                            await self.telegram.send(news_msg, cid=u_cid)
                        except Exception:
                            pass
            except Exception as e:
                print(f"DEBUG: News check error: {e}")

            await self._scan_all()
            # ✅ Watchdog uchun heartbeat
            try:
                with open('data/heartbeat.txt', 'w') as f:
                    f.write(str(time.time()))
            except: pass

            # 🧬 [GENETIC EVOLUTION] Har 1 soatda taklif (sozlamani faqat smc.genetic_autoapply o'zgartiradi)
            if datetime.now() - self.last_evolution > timedelta(hours=1):
                try:
                    history = self.db.get_stats(limit=100).get('history', [])
                    if len(history) >= 5:
                        self._apply_evolution(history)
                    self.last_evolution = datetime.now()
                except Exception as e:
                    print(f"[GENETIC ERROR] Evolyutsiya xatosi: {e}")

            print(f"[SYSTEM] Skanerlash yakunlandi ({datetime.now().strftime('%H:%M:%S')}). 3 daqiqa kutish...", flush=True)
            await asyncio.sleep(180)

    async def _scan_symbol(self, s):
        """Bitta simvolni skanerlaydi (ma'lumot, kutilayotgan signallar, MTF, signal, yuborish)."""
        print(f"[SCANNER] {s} tekshirilmoqda...")
        sig = None
        # smc.closed_candle_only: true bo'lsa, yopilmagan sham tashlanadi (sukut: o'chiq)
        fetch_kwargs = {'closed_only': True} if self.cfg.get('smc', {}).get('closed_candle_only') else {}
        df = await self.exchange.fetch_ohlcv(s, self.cfg.get('timeframe', '15m'), limit=200, **fetch_kwargs)
        if df is not None and not df.empty:
            curr_p = float(df['close'].iloc[-1])

            # ✅ LIVE PENDING CHECK (Breakeven & Timeout)
            await self._process_pending_signals(s, df)

            # ✅ #3: MTF HTF trend ni kesh orqali olish
            htf_trend = self.watcher.get_cached_trend(s)
            if htf_trend is None:
                try:
                    htf_trend = await self.watcher.get_htf_trend(s)
                    if htf_trend:
                        self.watcher.update_mtf_cache(s, htf_trend, self.lock)
                except Exception:
                    htf_trend = None

            with self.lock:
                self.bot_state['symbols'][s]['price'] = curr_p
                if htf_trend:
                    self.bot_state['symbols'][s]['htf_trend'] = htf_trend
                self.bot_state['loss_streak'] = self.trades.loss_streak  # ✅ sinxronizatsiya
                save_state(self.bot_state)
                # ✅ Deploy: extras ham saqlanadi
                save_extras(
                    self.telegram.price_alerts,
                    self.trades._sent_signals,
                    self.telegram.onboarding_done
                )

            # ✅ Yuqori oyna ma'lumotlari: skaner oynasidan QAT'IY yuqori (1h -> 4h); mtf.enabled: false bo'lsa yuklanmaydi
            htf_df = None
            if (self.cfg.get('mtf') or {}).get('enabled', True):
                try:
                    htf_df = await self.exchange.fetch_ohlcv(s, self.watcher.htf_timeframe(), limit=250)
                except Exception:
                    pass  # HTF bo'lmasa neutral holatda ishlaydi

            # ✅ Signal generatsiyasi (yangi SMC mantiq bilan)
            from core.indicator import GeminiIndicator
            ind = GeminiIndicator(self.cfg)
            sig = ind.generate_signal(df, s, self.cfg.get('timeframe', '15m'), self.trades.loss_streak, htf_df=htf_df)
            if not sig:
                import random
                if random.randint(1, 10) == 1: print(f"[LOG] {s} da hozircha SMC setup yo'q.")

            min_q = self.cfg.get('smc', {}).get('min_quality', 75.0)
            if sig and sig.quality >= min_q:
                logger.info(f"🎯 [SIGNAL DETECTED] {s} | Quality: {sig.quality}% | Direction: {sig.direction}")
                # Tartib: yangilik bloki -> takror to'xtatish -> AI (qarang: _review_signal)
                status, safe_ai_reason = await self._review_signal(s, sig, df)
                if status != 'ok':
                    print(f"[SIGNAL] {s}: {status}")
                    return

                # ✅ SPRINT 1 #1: Chart rasm generatsiyasi
                chart_buf = None
                try:
                    chart_buf = await generate_chart_buffer(df)
                except Exception as e:
                    print(f"[CHART] Rasm generatsiyasida xato: {e}")

                print(f"📤 [TELEGRAM] Xabar yuborilmoqda...")
                await self.trades.process_and_send_signal(s, sig, self.bot_state, ai_reason=safe_ai_reason, chart_buf=chart_buf)
                print(f"✅ [SUCCESS] {s} yuborildi!")
            elif sig:
                print(f"[SKIP] {s} signal sifati past ({sig.quality}% < {min_q}%)")

    async def _scan_all(self):
        """Simvollarni parallel (cheklangan) skanerlaydi.

        `scan.concurrency` (sukut 3; 1 = avvalgidek ketma-ket) ta simvol bir vaqtda,
        har biridan keyin `scan.pause_sec` (sukut 10 s) pauza: birja so'rovlari tezligi
        cheklangan qoladi. Bitta simvolning xatosi boshqalarni to'xtatmaydi.
        """
        scan_cfg = self.cfg.get('scan') or {}
        try:
            conc = int(scan_cfg.get('concurrency', 3))
        except (TypeError, ValueError):
            conc = 3
        if conc < 1:
            conc = 3
        try:
            pause = max(0.0, float(scan_cfg.get('pause_sec', 10)))
        except (TypeError, ValueError):
            pause = 10.0
        sem = asyncio.Semaphore(conc)

        async def one(sym):
            async with sem:
                try:
                    await self._scan_symbol(sym)
                except Exception as e:
                    logger.error(f"[SCANNER] {sym} xato: {e}")
                await asyncio.sleep(pause)

        await asyncio.gather(*(one(sym) for sym in list(self.cfg['symbols'])))

    def _signal_cooldown_window(self):
        """Bir xil (simvol, yo'nalish) setup qayta ko'rib chiqilmaydigan oyna (daqiqa)."""
        custom = (self.cfg.get('smc') or {}).get('signal_cooldown_min')
        if custom is not None:
            try:
                return max(0.0, float(custom))
            except (TypeError, ValueError):
                pass
        return SignalGate.window_for_timeframe(self.cfg.get('timeframe', '15m'))

    async def _news_blocks(self, symbol):
        """Shu instrumentga hozir ta'sir qiladigan yuqori ta'sirli yangiliklar (xatoda: bo'sh)."""
        try:
            return await self.news.blocking_events(symbol) or []
        except Exception as e:
            logger.warning(f"[NEWS FILTER] {symbol}: yangilik tekshiruvi xatosi: {e}")
            return []

    async def _notify_ai_error(self, symbol, safe_text):
        """AI ishlamaganini xabar qiladi, lekin 30 daqiqada bir martadan ko'p emas."""
        now = time.monotonic()
        last = getattr(self, '_ai_error_notice_at', None)
        if last is not None and now - last < 1800:
            return
        self._ai_error_notice_at = now
        await self.telegram.send(
            f"⚠️ <b>AI tekshiruvi ishlamadi ({symbol}):</b>\n\n{safe_text}\n\n"
            "<i>Signal yuborilmadi; keyingi skanerda qayta tekshiriladi.</i>"
        )

    @staticmethod
    def _sanitize_sym(sym: str) -> str:
        import re as _re
        return _re.sub(r"[^A-Za-z0-9_-]+", "_", str(sym or "UNKNOWN")).strip("_") or "UNKNOWN"

    def _update_symbol_dashboard(self, s, sig, chart_bytes=None, ai_reason="", ai_verdict="PENDING"):
        safe_key = self._sanitize_sym(s)
        chart_url = None
        if chart_bytes:
            charts_dir = Path("static/charts")
            charts_dir.mkdir(parents=True, exist_ok=True)
            chart_file = charts_dir / f"{safe_key}.png"
            tmp_file = charts_dir / f"{safe_key}.png.tmp"
            tmp_file.write_bytes(chart_bytes)
            tmp_file.replace(chart_file)
            chart_url = f"/api/chart/{safe_key}?t={int(datetime.now(timezone.utc).timestamp())}"

        sess_info = current_session()
        sess_name = sess_info.get("name", "") if isinstance(sess_info, dict) else str(sess_info or "")
        smc_summary = {
            "direction": getattr(sig, "direction", ""),
            "quality": getattr(sig, "quality", 0),
            "entry": round(float(getattr(sig, "entry", 0.0)), 5),
            "sl": round(float(getattr(sig, "sl", 0.0)), 5),
            "tp1": round(float(getattr(sig, "tp1", 0.0)), 5),
            "session": sess_name,
            "reason": getattr(sig, "reason", ""),
        }
        with self.lock:
            sym_entry = self.bot_state.setdefault("symbols", {}).setdefault(s, {})
            if chart_url:
                sym_entry["chart_url"] = chart_url
            sym_entry["last_analysis_time"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            sym_entry["smc_summary"] = smc_summary
            sym_entry["ai_reason"] = ai_reason or sym_entry.get("ai_reason", "")
            sym_entry["ai_verdict"] = ai_verdict
            try:
                entries = shadow_journal.load_entries()
                self.bot_state["shadow_summary"] = shadow_journal.summarize_journal(entries)
            except Exception:
                pass
            save_state(self.bot_state)

    async def _review_signal(self, s, sig, df):
        """Skaner signalini tekshiradi. (holat, ai_sababi) qaytaradi.

        Holatlar: 'ok' | 'news_blocked' | 'cooldown' | 'ai_rejected' | 'ai_error'.
        Tartib: yangilik (darvozani sarflamaydi) -> takror to'xtatish -> AI.
        """
        import html

        blocked = await self._news_blocks(s)
        if blocked:
            ev = blocked[0]
            logger.info(
                f"[NEWS FILTER] {s} signali bloklandi: {ev.get('country')} "
                f"{ev.get('event') or ev.get('title')} ({ev.get('minutes_to')} daq)"
            )
            return 'news_blocked', None

        self.signal_gate.window = timedelta(minutes=self._signal_cooldown_window())
        if not self.signal_gate.allow(s, sig.direction):
            return 'cooldown', None

        safe_ai_reason = None
        if self.bot_state.get('settings', {}).get('ai_review_enabled', True):
            logger.info(f"🤖 [AI REVIEW START] Sending {s} signal to Gemini for validation...")
            sig_data = {
                'symbol': s,
                'direction': sig.direction,
                'entry': round(float(sig.entry), 5),
                'sl': round(float(sig.sl), 5),
                'tp1': round(float(sig.tp1), 5),
                'tp2': round(float(sig.tp2), 5) if sig.tp2 else None,
                'tp3': round(float(sig.tp3), 5) if sig.tp3 else None,
                'quality': sig.quality,
                'reason': sig.reason,
                'time_utc': datetime.now(timezone.utc).strftime('%H:%M')
            }
            # ✅ Grafik rasmini yaratish
            from core.indicator import GeminiIndicator
            chart_bytes = GeminiIndicator(self.cfg).draw_chart_bytes(df, s, sig)
            provider = self.db.get_setting("ai_provider", "GEMINI")
            is_appr, ai_reason = await self.telegram.ai.evaluate_trade_signal(sig_data, image_bytes=chart_bytes, provider=provider)
            safe_ai_reason = html.escape(ai_reason) if ai_reason else ""

            if parse_verdict(ai_reason) == 'error':
                # AI ishlamadi: bu "rad etish" emas. Darvozani ochamiz, keyingi skanerda qayta uriniladi.
                self.signal_gate.release(s, sig.direction)
                await self._notify_ai_error(s, safe_ai_reason)
                return 'ai_error', None
            sess_info = current_session()
            sess_name = sess_info.get("name", "") if isinstance(sess_info, dict) else str(sess_info or "")
            if not is_appr:
                print(f"❌ [AI REJECT] {s} rad etildi.")
                self._update_symbol_dashboard(s, sig, chart_bytes=chart_bytes, ai_reason=ai_reason or "", ai_verdict="REJECT")
                shadow_journal.record_signal(
                    symbol=s, direction=sig.direction, timeframe=self.cfg.get('timeframe', '15m'),
                    entry=sig.entry, sl=sig.sl, tp1=sig.tp1, tp2=sig.tp2,
                    ai_verdict="REJECT", quality_score=sig.quality, session=sess_name,
                )
                msg = f"❌ <b>AI RAD ETDI ({s}):</b>\n\n{safe_ai_reason}\n\n<i>Signal bekor qilindi (Savdoga kiritilmadi).</i>"
                await self.telegram.send(msg)
                return 'ai_rejected', None
            print(f"✅ [AI APPROVE] {s} tasdiqlandi!")
            self._update_symbol_dashboard(s, sig, chart_bytes=chart_bytes, ai_reason=ai_reason or "", ai_verdict="APPROVE")
            shadow_journal.record_signal(
                symbol=s, direction=sig.direction, timeframe=self.cfg.get('timeframe', '15m'),
                entry=sig.entry, sl=sig.sl, tp1=sig.tp1, tp2=sig.tp2,
                ai_verdict="APPROVE", quality_score=sig.quality, session=sess_name,
            )
            return 'ok', safe_ai_reason
        # AI tekshiruvi o'chiq bo'lsa ham dashboard va soya jurnaliga yozamiz
        from core.indicator import GeminiIndicator
        chart_bytes = GeminiIndicator(self.cfg).draw_chart_bytes(df, s, sig)
        self._update_symbol_dashboard(s, sig, chart_bytes=chart_bytes, ai_reason="AI review o'chiq (SMC)", ai_verdict="NO_AI")
        shadow_journal.record_signal(
            symbol=s, direction=sig.direction, timeframe=self.cfg.get('timeframe', '15m'),
            entry=sig.entry, sl=sig.sl, tp1=sig.tp1, tp2=sig.tp2,
            ai_verdict="NO_AI", quality_score=sig.quality,
        )
        return 'ok', safe_ai_reason

    def _apply_evolution(self, history, settings_path='config/settings.yaml'):
        """Genetik optimizator taklifini xavfsiz qo'llaydi (qarang: utils/optimizer_guard.py)."""
        best_dna = self.optimizer.evolve(history)
        suggested = round(best_dna['min_quality'], 1)
        smc = self.cfg.setdefault('smc', {})
        decision = decide_min_quality(
            smc.get('min_quality', 75.0), suggested, len(history),
            autoapply=bool(smc.get('genetic_autoapply', False)),
        )
        print(decision.note)
        if decision.applied:
            update_yaml_key(settings_path, ('smc', 'min_quality'), decision.value)
            smc['min_quality'] = decision.value
        return decision

    async def _news_loop(self):
        """Fundamental yangiliklarni kuzatish va xabar berish"""
        from utils.news import NewsWatcher
        self.news_watcher = NewsWatcher(self.cfg)
        print("[SYSTEM] Yangiliklar monitori faollashdi.")
        while True:
            try:
                upcoming = await self.news_watcher.check_upcoming_news()
                for item in upcoming:
                    msg = self.news_watcher.format_news_alert(item)
                    await self.telegram.send(msg)
                    for u_cid in self.telegram.get_active_user_ids():
                        try:
                            await self.telegram.send(msg, cid=u_cid)
                        except Exception:
                            pass
                    print(f"[NEWS] {item.get('event')} yuborildi.")
            except Exception as e:
                print(f"[ERROR] News Loop: {e}")
            
            await asyncio.sleep(900)  # Har 15 daqiqada tekshirish

    async def _reconcile_signals_with_mt5(self) -> int:
        """PENDING signallarni MT5 dagi HAQIQIY yopilgan bitim natijasi bilan yopadi.

        Virtual monitor faqat asl SL/TP1 ga qaraydi; SL qo'lda o'zgartirilgan (masalan,
        yangilikdan keyin) va MT5 da yopilgan bitim signalda ko'rinmay qolardi. Mos bitim
        topilsa signal 'WIN/LOSS/BE (MT5)' bo'ladi, R haqiqiy yopilish narxidan olinadi.
        MT5 ulanmagan yoki mos bitim yo'q bo'lsa — hech narsa o'zgarmaydi. Yopilganlar soni.
        """
        pending = self.db.get_pending_signals_full()
        if not pending:
            return 0
        mt5c = getattr(self.trades, 'mt5', None)
        if mt5c is None:
            return 0
        positions = await asyncio.to_thread(mt5c.get_closed_positions, 4)
        if not isinstance(positions, list):
            logger.info("[RECONCILE] MT5 ulanmagan: %d ta PENDING signal virtual kuzatuvda", len(pending))
            return 0
        if not positions:
            logger.info("[RECONCILE] %d ta PENDING signal, MT5 da yopilgan bitim yo'q", len(pending))
            return 0
        offset = await asyncio.to_thread(mt5c.get_server_utc_offset, pending[0]['symbol'])
        claimed = self.db.get_claimed_mt5_tickets()

        done = 0
        for sig in pending:  # id bo'yicha o'sish: eng eski signal birinchi bog'lanadi
            pos = signal_reconcile.match_signal(sig, positions, claimed, server_offset_sec=offset)
            if pos is None:
                logger.info("[RECONCILE] %s %s: %d ta yopilgan bitim ichidan mos topilmadi",
                            sig['symbol'], sig['direction'], len(positions))
                continue
            label, r = signal_reconcile.classify(sig, pos)
            if not self.db.finalize_signal_from_mt5(sig['id'], label, r, pos.position_id):
                continue
            claimed.add(pos.position_id)
            done += 1
            with self.lock:
                if label.startswith('WIN'):
                    self.trades.handle_win()
                elif label.startswith('LOSS'):
                    self.trades.handle_loss()
                self.bot_state['loss_streak'] = self.trades.loss_streak
                save_state(self.bot_state)
            icon = signal_reconcile.result_icon(label)
            await self.telegram.send(
                f"{icon} <b>{sig['symbol']} {sig['direction']}</b> — natija MT5 dan olindi\n"
                f"Natija: <b>{label}</b> | {r:+.2f}R | ${pos.pnl:+.2f}\n"
                f"Kirish: <code>{pos.open_price:.5g}</code> → Yopilish: <code>{pos.close_price:.5g}</code>\n"
                f"<i>SL qo'lda o'zgartirilgan bo'lsa ham, natija haqiqiy yopilish narxidan hisoblandi.</i>"
            )
        return done

    async def _monitor_loop(self):
        """Virtual Monitoring: Berilgan signallarning natijasini (SL/TP) tekshirib boradi"""
        print("[MONITOR] Virtual Signal Monitor ishga tushdi...")
        while True:
            if self.bot_state.get('panic_request'):
                await asyncio.sleep(30)
                continue
            # MT5 dagi haqiqiy natija virtual (asl SL/TP) tekshiruvdan USTUN
            try:
                await self._reconcile_signals_with_mt5()
            except Exception as e:
                print(f"[MONITOR] MT5 natijasini bog'lashda xato: {e}")
            try:
                pending = self.db.get_pending_signals()
                if pending:
                    for sig_row in pending:
                        current_symbol = "Unknown"
                        try:
                            # sid, symbol, side, entry, sl, tp1 = sig
                            sid = sig_row[0]
                            current_symbol = sig_row[1]
                            side = sig_row[2]
                            entry = sig_row[3]
                            sl = sig_row[4]
                            tp1 = sig_row[5]
                            
                            # Eski versiyadagi (SL/TP kiritilmagan) signallarni o'tkazib yuborish
                            if sl is None or tp1 is None:
                                self.db.update_signal_result(sid, 'IGNORED (OLD)')
                                continue

                            # Signal berilgandan beri barcha 15m shamlar (high/low bo'yicha tekshiriladi)
                            sig_ts = sig_row[6] if len(sig_row) > 6 else None
                            df_price = await self.exchange.fetch_ohlcv(current_symbol, '15m', limit=bars_needed(sig_ts))
                            if df_price is None or df_price.empty:
                                # Exception otmaymiz: signal PENDING qoladi, keyingi sikl qayta urinadi
                                logger.warning(
                                    "[MONITOR] %s: narx olinmadi (ma'lumot manbai javob bermadi) — "
                                    "signal PENDING, 5 daqiqadan keyin qayta tekshiriladi.",
                                    current_symbol)
                                continue
                            price = df_price['close'].iloc[-1]
                            
                            # SL/TP ga soya bilan tegish ham hisobga olinadi; ikkalasi bir shamda bo'lsa LOSS
                            result = evaluate_outcome(side, sl, tp1, bars_since(df_price, sig_ts))
                            
                            if result:
                                self.db.update_signal_result(sid, result)
                                r_gain = float(self.cfg.get('tp', {}).get('tp1_mult', 1.5)) if 'WIN' in result else -1.0
                                self.db.add_history(datetime.now().strftime('%H:%M'), current_symbol, side.upper()=='BUY', entry, result, r_gain)
                                
                                # BALANSNI YANGILASH VA LOSS STREAK NI BOSHQARISH
                                with self.lock:
                                    curr_bal = self.bot_state.get('terminal', {}).get('balance', 5000.0)
                                    risk_pct = float(self.cfg.get('trend', {}).get('risk_perc', 2.0))
                                    risk_amount = curr_bal * (risk_pct / 100)
                                    
                                    if 'WIN' in result:
                                        profit_mult = float(self.cfg.get('tp', {}).get('tp1_mult', 1.5))
                                        new_bal = curr_bal + (risk_amount * profit_mult)
                                        self.trades.handle_win()
                                    else:
                                        new_bal = curr_bal - risk_amount
                                        self.trades.handle_loss()
                                    
                                    self.bot_state['terminal']['balance'] = round(new_bal, 2)
                                    self.bot_state['loss_streak'] = self.trades.loss_streak
                                    save_state(self.bot_state)
                                    save_extras(
                                        self.telegram.price_alerts,
                                        self.trades._sent_signals,
                                        self.telegram.onboarding_done
                                    )

                                await self.telegram.send(f"✅ <b>VIRTUAL NATIJA: {current_symbol}</b>\nNatija: {result}\nNarx: {price}\nYangi Balans: <b>${self.bot_state['terminal']['balance']}</b>")
                                print(f"[MONITOR] {current_symbol} natijasi: {result}")
                        except Exception as inner_e:
                            print(f"[MONITOR ERROR] {current_symbol} signalini tekshirishda xato: {inner_e}")
                            continue # Bitta signaldagi xato boshqalariga ta'sir qilmasligi kerak
                            
            except Exception as e:
                print(f"[MONITOR ERROR] Asosiy xato: {e}")
            
            await asyncio.sleep(300) # Har 5 daqiqada tekshiradi

    async def _process_webhook_item(self, item, now=None):
        """Bitta webhook yozuvi: eskirganlik -> tekshiruv -> AI -> manager. Holat qaytaradi:
        'sent' | 'stale' | 'invalid' | 'rejected' | 'ai_error'."""
        from collections import namedtuple
        import html

        received_at = item.get('received_at') if isinstance(item, dict) else None
        if is_stale(received_at, now):
            logger.warning("[WEBHOOK] Eskirgan signal tashlab yuborildi.")
            return 'stale'
        try:
            data = validate_signal(item, self.cfg.get('symbols', []))
        except WebhookError as e:
            logger.warning(f"[WEBHOOK] Signal rad etildi: {e}")
            return 'invalid'

        sym = data['symbol']
        ai_reason = None
        if self.bot_state.get('settings', {}).get('ai_review_enabled', True):
            logger.info(f"🤖 Webhook signal AI tahliliga yuborilmoqda: {sym}")
            provider = self.db.get_setting("ai_provider", "GEMINI")
            is_appr, raw_reason = await self.telegram.ai.evaluate_trade_signal(data, provider=provider)
            ai_reason = html.escape(raw_reason) if raw_reason else ""
            if parse_verdict(raw_reason) == 'error':
                logger.warning(f"[WEBHOOK] {sym}: AI ishlamadi, signal o'tkazilmadi.")
                return 'ai_error'
            if not is_appr:
                msg = f"❌ <b>AI RAD ETDI ({sym}):</b>\n\n{ai_reason}\n\n<i>Signal bekor qilindi (Savdoga kiritilmadi).</i>"
                await self.telegram.send(msg)
                return 'rejected'

        SigObj = namedtuple('Signal', ['direction', 'entry', 'sl', 'tp1', 'tp2', 'tp3', 'quality', 'reason', 'timestamp'])
        sig_obj = SigObj(
            direction=data['direction'],
            entry=data['entry'],
            sl=data['sl'],
            tp1=data['tp1'],
            tp2=data['tp2'],
            tp3=data['tp3'],
            quality=95.0,  # Pine Script signals usually high quality
            reason=data['reason'] or 'Webhook TradingView Signal',
            timestamp=datetime.now()
        )
        await self.trades.process_and_send_signal(sym, sig_obj, self.bot_state, ai_reason=ai_reason)
        return 'sent'

    async def _handle_webhook_batch(self, now=None):
        """Navbatdagi webhook yozuvlarini qayta ishlaydi; yuborilganlar sonini qaytaradi.
        PANIC rejimida navbatga tegmaydi (eskirganlari keyin avtomatik tashlanadi)."""
        if self.bot_state.get('panic_request'):
            return 0
        sent = 0
        for item in webhook_queue.drain():
            try:
                if await self._process_webhook_item(item, now) == 'sent':
                    sent += 1
            except Exception as e:
                logger.error(f"[WEBHOOK] Yozuvni qayta ishlashda xato: {type(e).__name__}: {e}")
        return sent

    async def _webhook_loop(self):
        """Dashboard /webhook orqali kelgan signallarni o'qib AI tasdiqlash uchun jo'natish."""
        while True:
            try:
                await self._handle_webhook_batch()
            except Exception as e:
                logger.error(f"[WEBHOOK] Navbat xatosi: {type(e).__name__}: {e}")
            await asyncio.sleep(2)  # 2 soniyada bir tekshiradi


    async def _heartbeat_loop(self):
        """Sprint 1 #3: Bot ishlab turganini tasdiqlash (har 5 daqiqada log, har 1 soatda xabar)."""
        hour_counter = 0
        while True:
            await asyncio.sleep(300)  # 5 daqiqa
            hour_counter += 1
            # 12 * 5 daqiqa = 1 soat
            if hour_counter >= 12:
                hour_counter = 0
                from datetime import datetime, timezone, timedelta
                uzt = datetime.now(timezone.utc) + timedelta(hours=5)
                loss_str = self.bot_state.get('loss_streak', 0)
                # ✅ Heartbeat'da extras saqlash (sinxronizatsiya)
                save_extras(
                    self.telegram.price_alerts,
                    self.trades._sent_signals,
                    self.telegram.onboarding_done
                )
                msg = (
                    f"❤️ <b>Bot ishlayapti</b> | {uzt.strftime('%H:%M')} UZT\n"
                    f"📊 Ketma-ket zarar: {loss_str}\n"
                    f"🔍 Kuzatilyotgan: {len(self.cfg.get('symbols', []))} ta instrument"
                )
                try:
                    await self.telegram.send(msg)
                except Exception: pass
            
            # ✅ Watchdog uchun heartbeat faylini yangilash
            try:
                with open('data/heartbeat.txt', 'w') as f:
                    f.write(str(time.time()))
            except: pass

            logger.debug("[HEARTBEAT] OK")

    async def _alert_hit(self, key, sym, target, state, now):
        """True: daraja kesib o'tildi/yetildi; False: yo'q; None: narx olinmadi.

        Birinchi kuzatuvda narx qaysi tomonda ekani eslab qolinadi (`state`). Keyingi
        tekshiruvlarda oxirgi tekshiruvdan beri 1 daqiqalik shamlarning high/low i
        qaraladi: soya bilan tegish va gap ham ushlanadi. Narx darajaning 0.1% ichida
        bo'lsa ham (avvalgidek) ishga tushadi.
        """
        bars = None
        try:
            bars = await self.exchange.fetch_ohlcv(sym, '1m', limit=10)
        except Exception:
            bars = None
        if bars is not None and not bars.empty and 'close' in bars.columns:
            price = float(bars['close'].iloc[-1])
        else:
            bars = None
            price = float(self.bot_state.get('symbols', {}).get(sym, {}).get('price', 0) or 0)
        if price <= 0 or target <= 0:
            return None
        near = abs(price - target) / target < 0.001
        prev = state.get(key)
        if prev is None:
            state[key] = {'side': 'above' if price > target else 'below', 'ts': now}
            return near or price == target
        hi = lo = price
        if bars is not None:
            recent = bars_since(bars, prev['ts'] - pd.Timedelta(minutes=1))
            if recent is not None and len(recent):
                if 'high' in recent.columns:
                    hi = max(hi, float(recent['high'].max()))
                if 'low' in recent.columns:
                    lo = min(lo, float(recent['low'].min()))
        crossed = (prev['side'] == 'below' and hi >= target) or (prev['side'] == 'above' and lo <= target)
        prev['ts'] = now
        return crossed or near

    async def _check_price_alerts(self, now=None):
        """Barcha price alertlarni bir marta tekshiradi (testlanadigan, tsiklsiz)."""
        now = pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now)
        state = self.__dict__.setdefault('_alert_state', {})
        live = set()
        for uid, alerts in list(self.telegram.price_alerts.items()):
            remaining = []
            for alert in alerts:
                try:
                    sym, target_price, direction = alert
                    key = (uid, sym, float(target_price), direction)
                    live.add(key)
                    hit = await self._alert_hit(key, sym, float(target_price), state, now)
                except Exception as e:
                    logger.error(f"[ALERT] {alert} tekshirishda xato: {e}")
                    remaining.append(alert)
                    continue
                if not hit:
                    remaining.append(alert)
                    continue
                state.pop(key, None)
                curr_p = self.bot_state.get('symbols', {}).get(sym, {}).get('price', 0) or target_price
                msg = (
                    f"🔔 <b>PRICE ALERT!</b>\n\n"
                    f"Instrument: <b>{sym}</b>\n"
                    f"Belgilangan narx: <code>{target_price}</code>\n"
                    f"Joriy narx: <code>{curr_p:.5g}</code>\n\n"
                    f"<i>Alert avtomatik o'chirildi.</i>"
                )
                await self.telegram.send(msg, cid=uid)
            self.telegram.price_alerts[uid] = remaining
        for k in list(state):
            if k not in live:
                state.pop(k, None)

    async def _price_alert_loop(self):
        """Price Alert: har 30 soniyada daraja kesib o'tilganini tekshirish."""
        while True:
            try:
                await asyncio.sleep(30)
                await self._check_price_alerts()
            except Exception as e:
                logger.error(f"[ALERT LOOP] Xato: {e}")

    async def run(self):
        # Telegram pollingni birinchi va alohida ishga tushiramiz
        tasks = [
            self.telegram.poll_updates(self.bot_state),
            self._market_loop(),
            self._ai_loop(),
            self._monitor_loop(),
            self._webhook_loop(),
            self._heartbeat_loop(),
            self._price_alert_loop()
        ]
        print("[SYSTEM] Barcha oqimlar (o'zaro bog'liq bo'lmagan) ishga tushirilmoqda...")
        await asyncio.gather(*tasks)

if __name__ == "__main__":
    bot_app = GeminiBot()
    
    # Dashboardni faqat lokalda yoqamiz (Serverda u xalaqit beradi)
    is_pa = "PYTHONANYWHERE_DOMAIN" in os.environ
    if not is_pa:
        try:
            from utils.dashboard import create_app
            import threading
            flask_app = create_app(bot_app.bot_state, bot_app.cfg, bot_app.lock)
            def run_flask():
                flask_app.run(host="0.0.0.0", port=8080, debug=False, use_reloader=False)
            threading.Thread(target=run_flask, daemon=True).start()
            print("--> Localhost Dashboard ishga tushdi -> http://127.0.0.1:8080")
        except Exception as e:
            print(f"⚠️ Dashboard ogohlantirishi: {e}")

    # Botning asosiy halqasi (Asyncio) ishga tushadi
    print(f"Titan V27.2 A+ MASTER ENGINE IS LIVE! (Server: {'PA' if is_pa else 'Local'})", flush=True)
    try:
        asyncio.run(bot_app.run())
    except KeyboardInterrupt:
        print("\n[STOP] Bot foydalanuvchi tomonidan to'xtatildi (Ctrl+C).", flush=True)
    except Exception as e:
        print(f"\n[FATAL ERROR] Bot to'xtadi: {e}", flush=True)
        import traceback
        traceback.print_exc()
        logger.critical(f"FATAL ERROR: {e}", exc_info=True)
    finally:
        print("[SYSTEM] Tizim yopilmoqda.", flush=True)