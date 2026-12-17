import logging, asyncio, aiohttp, json, os, yaml, io
import html
import time

from utils.ai_engine import AIEngine
from utils.database import DatabaseManager
from utils.mt5_client import MT5Client
from utils import risk_settings
from utils.robot_manager import RobotManager
from utils import signal_reconcile
from utils.telegram_text import split_caption, split_html, to_plain

logger = logging.getLogger(__name__)

class TelegramNotifier:
    def __init__(self, config, lock):
        self.cfg = config.get('telegram', {})
        self.lock = lock
        
        # 1. Telegram Token va Admins (.env birinchi navbatda)
        self.token = os.getenv("TELEGRAM_BOT_TOKEN") or self.cfg.get('bot_token')
        env_chat_ids = os.getenv("TELEGRAM_CHAT_ID")
        if env_chat_ids:
            self.admins = [c.strip() for c in env_chat_ids.split(',') if c.strip()]
        else:
            self.admins = [str(x).strip() for x in self.cfg.get('chat_id', [])]

        is_pa = "PYTHONANYWHERE_DOMAIN" in os.environ
        self.proxy = "http://proxy.server:3128" if is_pa else None
        self.base = f"https://api.telegram.org/bot{self.token}"
        
        # 2. AI Engine sozlamalari
        self.api_keys = config.get('gemini_ai', {}).get('api_keys', [])
        self.model_name = config.get('gemini_ai', {}).get('model', 'models/gemini-2.5-flash')
        
        self.ai = AIEngine(self.api_keys, self.model_name)
        
        self.db = DatabaseManager()
        self.mt5 = MT5Client(self.db)
        self.mt5.set_kill_switch_notifier(self._sync_kill_switch_alert)
        self.robots = RobotManager(self.db)
        self._session = None
        self.user_states = {}
        self.user_modules = {}
        self.temp_data = {}
        self.pending_trade_signals = {}
        self._mt5_monitor_started = False
        self.chat_history = {}
        self.MAX_HISTORY = 5
        self._yaml_lock = __import__('threading').Lock()
        self.price_alerts: dict = {}
        self.onboarding_done: set = set()
    
    async def get_ai_analysis(self, prompt, uid, context="technical", image_data=None):
        provider = self.db.get_setting("ai_provider", "GEMINI")
        return await self.ai.get_analysis(
            prompt, context_type=context, image_bytes=image_data, provider=provider
        )

    async def get_session(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45))
        return self._session

    async def _mt5_monitor_loop(self):
        """TP1 ga yetganda 50% qisman yopish va Auto-Breakeven (BU) nazorati."""
        while True:
            try:
                events = self.mt5.process_breakeven_and_partial()
                for ev in events:
                    await self.send(ev)
            except Exception as e:
                logger.warning(f"MT5 monitor xatosi: {e}")
            await self._flush_risk_alerts()
            await asyncio.sleep(8)

    async def _flush_risk_alerts(self):
        """MT5 kill-switch ogohlantirishlarini adminlarga yuboradi.

        MT5Client har ogohlantirishni kun/hafta davomida bir marta navbatga qo'yadi; bu yerda
        navbat bo'shatiladi (avto-savdo ham, qo'lda savdo ham shu yo'ldan o'tadi).
        """
        try:
            for text in self.mt5.drain_alerts():
                await self.send(text)
        except Exception as e:
            logger.warning(f"Kill-switch ogohlantirishini yuborib bo'lmadi: {e}")

    def _sync_kill_switch_alert(self, msg: str) -> bool:
        """MT5Client bildirgichi (v27.6): ishlayotgan event loopda xabarni rejalashtiradi.

        Loop yo'q bo'lsa (MT5 chaqiruvi ishchi oqimda) False qaytaradi: matn MT5Client
        navbatida qoladi va monitor sikli (``_flush_risk_alerts``) yuboradi, ya'ni
        ogohlantirish yo'qolmaydi.
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        tasks = self.__dict__.setdefault("_alert_tasks", set())
        task = loop.create_task(self.send(msg))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return True

    def _redact(self, value) -> str:
        """Xato matnidagi bot tokenini yashiradi (Bot API URL'i token'ni o'z ichiga oladi)."""
        text = str(value)
        token = getattr(self, "token", None)
        return text.replace(str(token), "***") if token else text

    @staticmethod
    def _retry_after(body: str) -> float:
        """429 javobidagi kutish vaqti (soniya); topilmasa 1, ko'pi bilan 30."""
        try:
            wait = float(json.loads(body)["parameters"]["retry_after"])
        except (ValueError, KeyError, TypeError):
            wait = 1.0
        return min(max(wait, 1.0), 30.0)

    async def send(self, text: str, cid=None, kb=None):
        if not cid:
            cids = self.admins
        else:
            cids = [cid]

        sess = await self.get_session()
        all_success = True
        for c in cids:
            # Teglarni buzmasdan bo'lish (ochiq teg keyingi bo'lakda qayta ochiladi)
            chunks = split_html(str(text), 4000)

            for i, chunk in enumerate(chunks):
                sent_this = False
                data = {'chat_id': c, 'text': chunk, 'parse_mode': 'HTML'}
                if kb and i == 0: data['reply_markup'] = kb

                print(f"[SENDING] To {c}...", flush=True)
                for attempt in range(3):
                    try:
                        async with sess.post(f"{self.base}/sendMessage", proxy=self.proxy, json=data, timeout=15) as r:
                            if r.status == 200:
                                print(f"[SENT] To {c}", flush=True)
                                sent_this = True
                                break
                            txt = await r.text()
                            print(f"[SEND FAIL] Chunk {i+1}/{len(chunks)} To {c}. Status {r.status}: {txt}", flush=True)
                            if r.status in (502, 503, 504):
                                await asyncio.sleep(1.5)
                            elif r.status == 429:
                                await asyncio.sleep(self._retry_after(txt))
                            elif r.status == 400 and data.get('parse_mode') and "parse entities" in txt.lower():
                                # HTML buzuq: xabar yo'qolmasin, oddiy matn qilib qayta yuboramiz
                                data.pop('parse_mode')
                                data['text'] = to_plain(chunk)
                            else:
                                break
                    except Exception as e:
                        print(f"[SEND ERROR] Attempt {attempt+1}: {self._redact(e)}", flush=True)
                        await asyncio.sleep(1)
                if not sent_this: all_success = False
                await asyncio.sleep(0.3)
        return all_success

    def get_active_user_ids(self) -> list:
        """Signallarni qabul qilishi kerak bo'lgan ACTIVE foydalanuvchilar (adminlardan tashqari)."""
        if self.db.get_setting("broadcast_signals", "ON") != "ON":
            return []
        admin_set = {str(a) for a in self.admins}
        users = self.db.get_all_users()
        return [
            str(u["user_id"]) for u in users
            if u.get("status") == "ACTIVE" and str(u.get("user_id")) not in admin_set
        ]

    async def send_action(self, cid, action="typing"):
        sess = await self.get_session()
        try:
            async with sess.post(f"{self.base}/sendChatAction", proxy=self.proxy, json={'chat_id': cid, 'action': action}) as r:
                return r.status == 200
        except: return False

    async def send_photo(self, photo: bytes, caption: str = "", cid=None, kb=None):
        import aiohttp as _aiohttp
        sess = await self.get_session()
        cids = [cid] if cid else self.admins
        success = True
        # Rasm sarlavhasi 1024 belgigacha. Sig'magan qismi yo'qolmaydi: alohida xabar bo'ladi.
        short_caption, rest = split_caption(str(caption), 1024)
        for c in cids:
            photo_sent = False
            try:
                data = _aiohttp.FormData()
                data.add_field('chat_id', str(c))
                data.add_field('caption', short_caption)
                data.add_field('parse_mode', 'HTML')
                if kb: data.add_field('reply_markup', kb)
                data.add_field('photo', photo, filename='chart.png', content_type='image/png')
                async with sess.post(f"{self.base}/sendPhoto", proxy=self.proxy, data=data) as r:
                    photo_sent = r.status == 200
            except Exception as e:
                logger.warning("send_photo error: %s", self._redact(e))
            if photo_sent:
                if rest:
                    success = (await self.send(rest, cid=c)) and success
            else:
                success = (await self.send(caption, cid=c, kb=kb)) and success
        return success

    async def poll_updates(self, bs):
        if not self._mt5_monitor_started:
            self._mt5_monitor_started = True
            asyncio.create_task(self._mt5_monitor_loop())

        off = 0
        off_file = ".tg_offset"
        try:
            if os.path.exists(off_file):
                with open(off_file) as f: off = int(f.read().strip() or 0)
        except: off = 0
        while True:
            try:
                with open('config/settings.yaml', 'r') as f:
                    cfg_full = yaml.safe_load(f)
                sess = await self.get_session()
                async with sess.get(f"{self.base}/getUpdates?offset={off+1}&timeout=30", proxy=self.proxy) as r:
                    if r.status == 200:
                        res = await r.json()
                        for u in res.get('result', []):
                            off = await self.handle_update(u, bs, cfg_full, sess, off_file)
                    else:
                        await asyncio.sleep(5)
            except Exception as e:
                import traceback
                error_trace = traceback.format_exc()
                try:
                    print(f"Polling Fatal Error:\n{error_trace}", flush=True)
                except: pass
                logger.error(f"Polling Fatal Error: {error_trace}")
                await asyncio.sleep(5)

    def _settings_kb(self, bs) -> str:
        ai_enabled = bs.get('settings', {}).get('ai_review_enabled', True)
        ai_btn = "🤖 AI Xulosa: 🟢 YOQ" if ai_enabled else "🤖 AI Xulosa: 🔴 O'CH"
        ai_provider = self.db.get_setting("ai_provider", "GEMINI")
        ai_provider_emoji = "🟢" if ai_provider == "GEMINI" else "🟣"
        ai_provider_btn = f"🧠 Provider: {ai_provider_emoji} {ai_provider}"
        ikb = {'keyboard': [
            [{'text': "🔌 Hisobga Ulanish"},     {'text': "📊 Ochiq Bitimlar"}],
            [{'text': "📋 Umumiy Holat"},       {'text': "🤖 Robotlar"}],
            [{'text': "🪙 Instrumentlar"},        {'text': "⏱ Taymfreym"}],
            [{'text': "💰 Risk %"},              {'text': "⚙️ Sifat"}],
            [{'text': "📊 Statistika (Win-rate)"}, {'text': "⚖️ Balans"}],
            [{'text': "📋 Bugungi Signallar"},    {'text': "📈 Oylik P&L"}],
            [{'text': "📜 Signal Tarixi"},        {'text': "🔔 Price Alert"}],
            [{'text': "🌍 Vaqt Zonasi"},          {'text': ai_btn}],
            [{'text': ai_provider_btn},          {'text': "👤 A'zolarni Boshqarish"}],
            [{'text': "🔙 Asosiy Menyu"}]
        ], 'resize_keyboard': True}
        return json.dumps(ikb)

    @staticmethod
    def _pos_limit_value(raw) -> int:
        """DB dagi limitni butun songa aylantiradi (buzuq qiymat: standart 1, manfiy: 0)."""
        try:
            return max(0, int(float(str(raw).strip().replace(",", "."))))
        except (TypeError, ValueError, OverflowError):
            return 1

    @staticmethod
    def pos_limit_label(raw) -> str:
        """Instrument limiti yozuvi: '1 ta', '3 ta' yoki 'Cheklovsiz' (0)."""
        n = TelegramNotifier._pos_limit_value(raw)
        return "Cheklovsiz" if n == 0 else f"{n} ta"

    @staticmethod
    def pos_limit_keyboard(raw) -> dict:
        """1 / 2 / 3 / Cheklovsiz (0) inline tugmalari; joriy tanlov ✅ bilan."""
        cur = TelegramNotifier._pos_limit_value(raw)

        def btn(n: int, text: str) -> dict:
            return {'text': ("✅ " if cur == n else "") + text, 'callback_data': f"mt5_poslim:{n}"}

        return {'inline_keyboard': [
            [btn(1, "1 ta"), btn(2, "2 ta"), btn(3, "3 ta")],
            [btn(0, "Cheklovsiz (0)")],
        ]}

    @staticmethod
    def pct_limit_keyboard(prefix: str, low: int, mid: int, high: int) -> dict:
        """Haftalik / umumiy DD limiti tugmalari: low / mid / high % va O'chirish (0)."""
        return {'inline_keyboard': [
            [{'text': f"🛡 {low}%", 'callback_data': f"{prefix}:{low}"},
             {'text': f"⚖️ {mid}%", 'callback_data': f"{prefix}:{mid}"}],
            [{'text': f"🔥 {high}%", 'callback_data': f"{prefix}:{high}"},
             {'text': "🔴 O'chirish (0%)", 'callback_data': f"{prefix}:0"}],
        ]}

    def _risk_limit_confirmation(self, alias: str) -> str:
        """Saqlangan limit haqida tasdiq xabari (qiymat bazadan qayta o'qiladi)."""
        if alias == "max_pos":
            current = self.db.get_setting("mt5_max_pos_per_symbol", "1")
            return f"✅ Instrument limiti belgilandi: <b>{self.pos_limit_label(current)}</b>"
        key, title = {
            "weekly_dd": ("mt5_weekly_dd_pct", "Haftalik zarar limiti"),
            "total_dd": ("mt5_total_dd_pct", "Umumiy Drawdown Kill-Switch"),
        }[alias]
        try:
            val = float(self.db.get_setting(key, "0"))
        except (TypeError, ValueError):
            val = 0.0
        label = "O'chirildi (0%)" if val == 0 else f"-{val:g}%"
        return f"✅ {title} belgilandi: <b>{label}</b>"

    async def _send_mt5_menu(self, uid: str):
        acc = self.mt5.get_account_info()
        auto_on = self.db.get_setting("mt5_auto_trade", "OFF") == "ON"
        auto_btn = "🤖 Avto-Savdo: 🟢 YOQ" if auto_on else "🤖 Avto-Savdo: 🔴 O'CH"
        dd_limit = self.db.get_setting("mt5_daily_dd_pct", "3.0")
        sp_limit = self.db.get_setting("mt5_max_spread_pips", "3.5")
        pos_lbl = self.pos_limit_label(self.db.get_setting("mt5_max_pos_per_symbol", "1"))
        wk_dd = self.db.get_setting("mt5_weekly_dd_pct", "6.0")
        tot_dd = self.db.get_setting("mt5_total_dd_pct", "12.0")
        d_tp = float(self.db.get_setting("mt5_dollar_tp", "0") or 0)
        d_sl = float(self.db.get_setting("mt5_dollar_sl", "0") or 0)
        dtpsl_lbl = f"TP ${d_tp:g} / SL ${d_sl:g}" if (d_tp > 0 or d_sl > 0) else "O'CH (SMC)"

        if acc.get("connected"):
            status_text = (
                f"🔌 <b>MT5 HISOB HOLATI: 🟢 ULANGAN</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 Login: <code>{acc['login']}</code>\n"
                f"🌐 Server: <code>{acc['server']}</code>\n"
                f"💰 Balans: <b>${acc['balance']:,.2f}</b>\n"
                f"📈 Equity: <b>${acc['equity']:,.2f}</b>\n"
                f"🆓 Free Margin: <b>${acc['free_margin']:,.2f}</b>\n"
                f"📊 Joriy P&L: <b>${acc['profit']:+,.2f}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🛡 Kunlik Zarar Limiti: <b>-{dd_limit}%</b>\n"
                f"📏 Maksimal Spread: <b>{sp_limit} pip</b>\n"
                f"📆 Haftalik Limit: <b>-{wk_dd}%</b> | 🛡 Umumiy DD: <b>-{tot_dd}%</b>\n"
                f"📊 Instrument limiti: <b>{pos_lbl}</b>\n"
                f"💵 $ TP / SL: <b>{dtpsl_lbl}</b>"
            )
        else:
            saved_login = self.db.get_setting("mt5_login", "")
            saved_srv = self.db.get_setting("mt5_server", "")
            hint = f"\n💾 Saqlangan: <code>{saved_login}</code> ({saved_srv})" if saved_login else ""
            status_text = (
                f"🔌 <b>MT5 HISOB HOLATI: 🔴 ULANMAGAN</b>{hint}\n\n"
                f"MetaTrader 5 hisobingizni ulash uchun <b>🔑 Login / Parol / Server</b> tugmasini bosing."
            )

        dtpsl_btn = f"💵 $ TP / SL (${d_tp:g}/${d_sl:g})" if (d_tp > 0 or d_sl > 0) else "💵 $ TP / SL (O'CH)"
        ikb = {'keyboard': [
            [{'text': "🔑 Login / Parol / Server"}, {'text': "🔄 Qayta Ulanish"}],
            [{'text': auto_btn}, {'text': "📊 Ochiq Bitimlar"}],
            [{'text': f"📉 Kunlik Limit ({dd_limit}%)"}, {'text': f"📆 Haftalik Limit ({wk_dd}%)"}],
            [{'text': f"🛡 Umumiy DD ({tot_dd}%)"}, {'text': f"📏 Spread Limiti ({sp_limit})"}],
            [{'text': dtpsl_btn}, {'text': f"📊 Instrument limiti: {pos_lbl}"}],
            [{'text': "🔌 Hisobdan Uzish"}],
            [{'text': "🔙 Sozlamalarga Qaytish"}]
        ], 'resize_keyboard': True}
        await self.send(status_text, cid=uid, kb=json.dumps(ikb))

        accs = self.mt5.list_accounts()
        acc_rows = []
        for a in accs:
            badge = "🟢" if a.get("is_active") else "⚪"
            tag = " [FAOL]" if a.get("is_active") else ""
            copy_ic = "🤖" if a.get("auto_copy") else "⏸"
            acc_rows.append([{
                'text': f"{badge} #{a['id']} {a['login']} ({a['server']}){tag} {copy_ic}",
                'callback_data': f"mt5_acc_view:{a['id']}"
            }])
        acc_rows.append([
            {'text': "➕ Yangi Hisob Qo'shish", 'callback_data': "mt5_acc_add"},
            {'text': "🌐 Barcha Hisoblar", 'callback_data': "mt5_acc_all"},
        ])
        await self.send(
            f"🏦 <b>Saqlangan MT5 Hisoblar ({len(accs)} ta):</b>\n"
            f"<i>Hisobni tanlab ochiq bitimlar, margin, pro statistika va Auto-Copy ni boshqaring:</i>",
            cid=uid,
            kb=json.dumps({'inline_keyboard': acc_rows})
        )

    async def _send_open_positions(self, uid: str):
        acc = self.mt5.get_account_info()
        if not acc.get("connected"):
            await self.send("🔴 MT5 hisob ulanmagan. Avval <b>🔌 Hisobga Ulanish</b> orqali ulaning.", cid=uid)
            return
        positions = self.mt5.get_open_positions()
        if not positions:
            await self.send("📊 <b>Ochiq Bitimlar:</b>\n\n⏳ Hozircha ochiq pozitsiya yo'q.", cid=uid)
            return

        robots_by_magic = {}
        if hasattr(self, "robots") and self.robots:
            for rob in self.robots.list_robots():
                if rob.get("magic"):
                    robots_by_magic[int(rob["magic"])] = rob

        total_pnl = sum(p["profit"] for p in positions)
        lines = [f"📊 <b>Ochiq Bitimlar ({len(positions)} ta) | Jami P&L: ${total_pnl:+,.2f}</b>\n"]
        inline_rows = []
        for p in positions[:15]:
            icon = "🟢" if p["type"] == "BUY" else "🔴"
            magic = int(p.get("magic") or 0)
            rob = robots_by_magic.get(magic)
            if rob:
                src_label = f"🤖 #{rob['id']} {rob['name']} (Magic: <code>{magic}</code>)"
            elif magic == 272026:
                src_label = "🚀 Titan Auto-Trade (Magic: <code>272026</code>)"
            elif magic:
                src_label = f"🔢 Magic: <code>{magic}</code>"
            else:
                src_label = "👤 Qo'lda / Boshqa (Magic: <code>0</code>)"
            cmt = (p.get("comment") or "").strip()
            if cmt:
                src_label += f" | 💬 <code>{cmt}</code>"
            lines.append(
                f"{icon} <b>#{p['ticket']} {p['symbol']}</b> {p['type']} {p['volume']} Lot\n"
                f"   {src_label}\n"
                f"   Kirish: <code>{p['price_open']}</code> → Joriy: <code>{p['price_current']}</code>\n"
                f"   SL: <code>{p['sl']}</code> | TP: <code>{p['tp']}</code> | P&L: <b>${p['profit']:+.2f}</b>"
            )
            inline_rows.append([
                {'text': f"🛡 BU #{p['ticket']}", 'callback_data': f"mt5_bu:{p['ticket']}"},
                {'text': f"❌ Yopish #{p['ticket']}", 'callback_data': f"mt5_close:{p['ticket']}"},
            ])
        await self.send("\n".join(lines), cid=uid, kb=json.dumps({'inline_keyboard': inline_rows}))

    async def _send_account_dashboard(self, uid: str, acc_id: int):
        data = self.mt5.get_account_analytics(acc_id, days=30, restore_active=True)
        rec = data.get("account_record") or self.mt5.get_account_record(acc_id)
        if not rec:
            await self.send("❌ Hisob topilmadi.", cid=uid)
            return
        if not data.get("connected"):
            kb = {'inline_keyboard': [
                [{'text': "📁 Terminal Yo'li Kiritish", 'callback_data': f"mt5_acc_path:{acc_id}"}],
                [{'text': "🗑 Hisobni O'chirish", 'callback_data': f"mt5_acc_del:{acc_id}"},
                 {'text': "🔙 Hisoblar Ro'yxati", 'callback_data': "mt5_acc_list"}],
            ]}
            await self.send(
                f"🔴 <b>HISOB #{rec['id']}: {rec['login']}</b> ({rec['server']})\n"
                f"Ulanib bo'lmadi:\n{data.get('error', 'Noma’lum xato')}",
                cid=uid, kb=json.dumps(kb)
            )
            return

        inf = data["info"]
        st = data["stats_30d"]
        pos_cnt = len(data.get("positions", []))
        active_txt = "🟢 FAOL HISOB" if rec.get("is_active") else "⚪ Zaxira / Qo'shimcha"
        copy_btn = "🤖 Auto-Copy: 🟢 YOQ" if rec.get("auto_copy") else "🤖 Auto-Copy: 🔴 O'CH"
        t_path = rec.get("terminal_path") or "Standart (Avto)"
        ml_txt = f"{inf['margin_level']:.1f}%" if inf["margin"] > 0 else "∞ (Yuklanish yo'q)"

        msg = (
            f"🏦 <b>HISOB #{rec['id']} — {inf['login']}</b> [{inf['trade_mode']}]\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🔖 Holat: <b>{active_txt}</b>\n"
            f"🏢 Broker: <b>{inf['company'] or inf['server']}</b> ({inf['server']})\n"
            f"⚖️ Yelkaa (Leverage): <b>1:{inf['leverage']}</b> | 💱 Valyuta: <b>{inf['currency']}</b>\n"
            f"📁 Terminal: <code>{t_path}</code>\n\n"
            f"💰 <b>Balans:</b> ${inf['balance']:,.2f} | 📈 <b>Equity:</b> ${inf['equity']:,.2f}\n"
            f"📊 <b>Floating P&L:</b> ${inf['profit']:+,.2f} ({inf['floating_pct']:+.2f}%)\n"
            f"🔒 <b>Margin:</b> ${inf['margin']:,.2f} | 🆓 <b>Free Margin:</b> ${inf['free_margin']:,.2f}\n"
            f"📐 <b>Margin Level:</b> {ml_txt}\n"
            f"🛡 <b>Kunlik P&L:</b> ${data['daily_pnl']:+,.2f} ({data['daily_dd_pct']:+.2f}% / Limit -{data['daily_limit_pct']}%)\n\n"
            f"📌 <b>Ochiq Bitimlar:</b> {pos_cnt} ta\n"
            f"🎯 <b>30 kunlik:</b> {st['trades']} ta bitim | Win-Rate: <b>{st['win_rate']}%</b> | PF: <b>{st['profit_factor']:.2f}</b>\n"
            f"💵 <b>30 kun Sof P&L:</b> ${st['net_profit']:+,.2f} | 📉 <b>Max DD:</b> ${st['max_dd_usd']:,.2f} ({st['max_dd_pct']:.1f}%)"
        )
        kb = {'inline_keyboard': [
            [{'text': f"📊 Ochiq Bitimlar ({pos_cnt})", 'callback_data': f"mt5_acc_pos:{acc_id}"},
             {'text': "📈 Pro Statistika (30 kun)", 'callback_data': f"mt5_acc_pro:{acc_id}"}],
            [{'text': "⚡ Faol Hisob Qilish", 'callback_data': f"mt5_acc_activate:{acc_id}"},
             {'text': copy_btn, 'callback_data': f"mt5_acc_autocopy:{acc_id}"}],
            [{'text': "📁 Terminal Yo'li", 'callback_data': f"mt5_acc_path:{acc_id}"},
             {'text': "🗑 O'chirish", 'callback_data': f"mt5_acc_del:{acc_id}"}],
            [{'text': "🔙 Hisoblar Ro'yxati", 'callback_data': "mt5_acc_list"}],
        ]}
        await self.send(msg, cid=uid, kb=json.dumps(kb))

    async def _send_account_positions(self, uid: str, acc_id: int):
        data = self.mt5.get_account_analytics(acc_id, days=7, restore_active=True)
        rec = data.get("account_record")
        if not data.get("connected"):
            await self.send(f"🔴 Hisob #{acc_id} ulanmadi: {data.get('error', '')}", cid=uid)
            return
        positions = data.get("positions", [])
        if not positions:
            kb = {'inline_keyboard': [[{'text': "🔙 Hisob Paneliga", 'callback_data': f"mt5_acc_view:{acc_id}"}]]}
            await self.send(f"📊 <b>Hisob #{acc_id} ({rec['login']}) — Ochiq Bitimlar:</b>\n\n⏳ Ochiq pozitsiya yo'q.", cid=uid, kb=json.dumps(kb))
            return

        robots_by_magic = {}
        if hasattr(self, "robots") and self.robots:
            for rob in self.robots.list_robots():
                if rob.get("magic"):
                    robots_by_magic[int(rob["magic"])] = rob

        total_pnl = sum(p["profit"] for p in positions)
        lines = [f"📊 <b>Hisob #{acc_id} ({rec['login']}) — Ochiq Bitimlar ({len(positions)} ta | P&L: ${total_pnl:+,.2f})</b>\n"]
        inline_rows = []
        for p in positions[:15]:
            icon = "🟢" if p["type"] == "BUY" else "🔴"
            magic = int(p.get("magic") or 0)
            rob = robots_by_magic.get(magic)
            if rob:
                src = f"🤖 #{rob['id']} {rob['name']} (Magic: <code>{magic}</code>)"
            elif magic == 272026:
                src = "🚀 Titan Auto-Trade (Magic: <code>272026</code>)"
            elif magic:
                src = f"🔢 Magic: <code>{magic}</code>"
            else:
                src = "👤 Qo'lda (Magic: <code>0</code>)"
            cmt = (p.get("comment") or "").strip()
            if cmt:
                src += f" | 💬 <code>{cmt}</code>"
            lines.append(
                f"{icon} <b>#{p['ticket']} {p['symbol']}</b> {p['type']} {p['volume']} Lot\n"
                f"   {src}\n"
                f"   Kirish: <code>{p['price_open']}</code> → Joriy: <code>{p['price_current']}</code>\n"
                f"   SL: <code>{p['sl']}</code> | TP: <code>{p['tp']}</code> | Swap: ${p.get('swap', 0):+.2f} | P&L: <b>${p['profit']:+.2f}</b>"
            )
            inline_rows.append([
                {'text': f"🛡 BU #{p['ticket']}", 'callback_data': f"mt5_acc_bu:{acc_id}:{p['ticket']}"},
                {'text': f"❌ Yopish #{p['ticket']}", 'callback_data': f"mt5_acc_close:{acc_id}:{p['ticket']}"},
            ])
        inline_rows.append([{'text': "🔙 Hisob Paneliga", 'callback_data': f"mt5_acc_view:{acc_id}"}])
        await self.send("\n".join(lines), cid=uid, kb=json.dumps({'inline_keyboard': inline_rows}))

    async def _send_account_pro_stats(self, uid: str, acc_id: int):
        data = self.mt5.get_account_analytics(acc_id, days=30, restore_active=True)
        rec = data.get("account_record")
        if not data.get("connected"):
            await self.send(f"🔴 Hisob #{acc_id} ulanmadi: {data.get('error', '')}", cid=uid)
            return
        inf = data["info"]
        st = data["stats_30d"]
        msg = (
            f"📈 <b>PRO TRADER STATISTIKASI — Hisob #{acc_id} ({inf['login']})</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📅 Davr: <b>Oxirgi {st['days']} kun</b> | Server: <code>{inf['server']}</code>\n\n"
            f"📊 <b>Bitimlar:</b> {st['trades']} ta (🟢 {st['wins']} Yutuq / 🔴 {st['losses']} Zarar)\n"
            f"🎯 <b>Win-Rate:</b> {st['win_rate']}%\n"
            f"⚡ <b>Profit Factor:</b> {st['profit_factor']:.2f}\n"
            f"⚖️ <b>O'rtacha R:R:</b> 1 : {st['rr_ratio']:.2f}\n\n"
            f"💵 <b>Sof Foyda (Net):</b> ${st['net_profit']:+,.2f}\n"
            f"   ├ Gross Profit: <b>+${st['gross_profit']:,.2f}</b>\n"
            f"   └ Gross Loss: <b>-${st['gross_loss']:,.2f}</b>\n\n"
            f"📏 <b>O'rtacha Bitim:</b>\n"
            f"   ├ O'rtacha Yutuq: <b>+${st['avg_win']:,.2f}</b>\n"
            f"   └ O'rtacha Zarar: <b>-${st['avg_loss']:,.2f}</b>\n\n"
            f"🏆 <b>Eng Katta Yutuq:</b> ${st['best_trade']:+,.2f}\n"
            f"💥 <b>Eng Katta Zarar:</b> ${st['worst_trade']:+,.2f}\n"
            f"🔥 <b>Max Yutuq Seriyasi:</b> {st['max_win_streak']} | ❄️ <b>Max Zarar Seriyasi:</b> {st['max_loss_streak']}\n"
            f"📉 <b>Max Drawdown:</b> ${st['max_dd_usd']:,.2f} ({st['max_dd_pct']:.2f}%)\n\n"
            f"⏱ <b>Qisqa Muddat:</b>\n"
            f"   ├ Bugun (yopiq): <b>${st['today_pnl']:+,.2f}</b>\n"
            f"   └ Oxirgi 7 kun: <b>${st['week_pnl']:+,.2f}</b>"
        )
        kb = {'inline_keyboard': [
            [{'text': "📊 Ochiq Bitimlar", 'callback_data': f"mt5_acc_pos:{acc_id}"},
             {'text': "🔙 Hisob Paneliga", 'callback_data': f"mt5_acc_view:{acc_id}"}]
        ]}
        await self.send(msg, cid=uid, kb=json.dumps(kb))

    async def _send_full_status(self, uid: str, bs: dict, cfg_full: dict):
        acc = self.mt5.get_account_info()
        auto_on = self.db.get_setting("mt5_auto_trade", "OFF") == "ON"
        default_q = float(cfg_full.get("smc", {}).get("min_quality", 75.0))
        min_q = float(self.db.get_setting("mt5_auto_quality", str(default_q)))
        risk_p = float(cfg_full.get("trend", {}).get("risk_perc", 2.0))
        dd_limit = float(self.db.get_setting("mt5_daily_dd_pct", "3.0"))
        sp_limit = float(self.db.get_setting("mt5_max_spread_pips", "3.5"))
        tf = cfg_full.get("timeframe", "1h")
        syms_cnt = len(cfg_full.get("symbols", []))
        ai_on = bs.get("settings", {}).get("ai_review_enabled", True)
        ai_prov = self.db.get_setting("ai_provider", "GEMINI")
        streak = bs.get("loss_streak", 0)

        if acc.get("connected"):
            positions = self.mt5.get_open_positions()
            flt_pnl = sum(p["profit"] for p in positions)
            _, _, dd_st = self.mt5.check_daily_drawdown()
            mt5_block = (
                f"🔌 <b>MT5 Hisob:</b> 🟢 ULANGAN (<code>{acc['login']}</code> | {acc['server']})\n"
                f"   ├ Balans: <b>${acc['balance']:,.2f}</b> | Equity: <b>${acc['equity']:,.2f}</b>\n"
                f"   └ Ochiq bitimlar: <b>{len(positions)} ta</b> (P&L: <b>${flt_pnl:+,.2f}</b> | Bugun DD: {dd_st.get('dd_pct', 0)}%)"
            )
        else:
            mt5_block = "🔌 <b>MT5 Hisob:</b> 🔴 ULANMAGAN"

        robots_list = self.robots.list_robots()
        run_cnt = sum(1 for r in robots_list if r["status"] in ("RUNNING", "READY"))
        rob_lines = ", ".join([f"{r['name']} (#{r['magic']})" for r in robots_list[:5]]) or "Yo'q"

        # Professional tavsiyalar & normal/xavfsiz chegaralar
        advice = []
        if risk_p > 2.0:
            advice.append(f"⚠️ <b>Risk ({risk_p}%):</b> Yuqori! Normal/xavfsiz: <b>0.5% – 2.0%</b>")
        else:
            advice.append(f"✅ <b>Risk ({risk_p}%):</b> Normal / Xavfsiz (0.5% – 2.0%)")

        if dd_limit > 5.0:
            advice.append(f"⚠️ <b>Kunlik Limit (-{dd_limit}%):</b> Katta! Normal/xavfsiz: <b>-2.0% – -5.0%</b>")
        else:
            advice.append(f"✅ <b>Kunlik Limit (-{dd_limit}%):</b> Normal / Xavfsiz (-2.0% – -5.0%)")

        if sp_limit > 8.0:
            advice.append(f"⚠️ <b>Spread Limiti ({sp_limit} pip):</b> Keng! Normal/xavfsiz: <b>2.0 – 5.0 pip</b>")
        else:
            advice.append(f"✅ <b>Spread Limiti ({sp_limit} pip):</b> Normal / Xavfsiz (2.0 – 5.0 pip)")

        if min_q < 65.0:
            advice.append(f"⚠️ <b>Signal Sifati ({min_q}%):</b> Past! Normal/xavfsiz: <b>75% – 90%</b>")
        else:
            advice.append(f"✅ <b>Signal Sifati ({min_q}%):</b> Normal / Xavfsiz (75% – 90%)")

        msg = (
            f"📋 <b>UMUMIY TIZIM HOLATI</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{mt5_block}\n\n"
            f"🤖 <b>Avto-Savdo:</b> {'🟢 YOQILGAN' if auto_on else '🔴 OCHIRILGAN'} (Sifat ≥ <b>{min_q}%</b>)\n"
            f"🛡 <b>Auto-BU & 50% Partial Close:</b> 🟢 FAOL\n"
            f"📉 <b>Ketma-ket Zarar (Streak):</b> {streak}\n\n"
            f"⚙️ <b>Strategiya & AI:</b>\n"
            f"   ├ Taymfreym: <b>{tf}</b> | Juftliklar: <b>{syms_cnt} ta</b>\n"
            f"   └ AI Xulosa: {'🟢 YOQ' if ai_on else '🔴 OCH'} | Provider: <b>{ai_prov}</b>\n\n"
            f"🦾 <b>Robotlar ({len(robots_list)} ta / Aktiv: {run_cnt}):</b> {rob_lines}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧠 <b>Treyder Tavsiyasi va Xavfsizlik:</b>\n" + "\n".join(advice)
        )
        await self.send(msg, cid=uid)

    async def _send_robots_menu(self, uid: str):
        items = self.robots.list_robots()
        if not items:
            text = (
                "🤖 <b>Savdo Robotlari (EA / Bot)</b>\n\n"
                "⏳ Hozircha robot yuklanmagan.\n"
                "<b>➕ Robot Yuklash</b> tugmasini bosib <code>.py</code>, <code>.ex5</code> yoki <code>.mq5</code> fayl yuboring."
            )
            ikb_inline = None
        else:
            lines = ["🤖 <b>Yuklangan Savdo Robotlari:</b>\n"]
            inline_rows = []
            for r in items[:15]:
                st_icon = "🟢" if r["status"] in ("RUNNING", "READY") else "🔴"
                lines.append(
                    f"{st_icon} <b>#{r['id']} {r['name']}</b> [{r['type']}]\n"
                    f"   Juftlik: {r['symbol']} ({r['timeframe']}) | Magic: <code>{r['magic']}</code> | Holat: <b>{r['status']}</b>"
                )
                if r["type"] == "PYTHON":
                    if r["status"] == "RUNNING":
                        inline_rows.append([
                            {'text': f"⏹ To'xtat #{r['id']}", 'callback_data': f"rob_stop:{r['id']}"},
                            {'text': f"📄 Log #{r['id']}", 'callback_data': f"rob_logs:{r['id']}"},
                            {'text': f"🗑 #{r['id']}", 'callback_data': f"rob_del:{r['id']}"},
                        ])
                    else:
                        inline_rows.append([
                            {'text': f"▶️ Yoq #{r['id']}", 'callback_data': f"rob_start:{r['id']}"},
                            {'text': f"📄 Log #{r['id']}", 'callback_data': f"rob_logs:{r['id']}"},
                            {'text': f"🗑 #{r['id']}", 'callback_data': f"rob_del:{r['id']}"},
                        ])
                else:
                    tog_lbl = f"⏸ Pauza #{r['id']}" if r["status"] in ("READY", "RUNNING") else f"▶️ Faol #{r['id']}"
                    inline_rows.append([
                        {'text': f"📊 Holat #{r['id']}", 'callback_data': f"rob_stat:{r['id']}"},
                        {'text': tog_lbl, 'callback_data': f"rob_toggle:{r['id']}"},
                        {'text': f"🛑 Yop #{r['id']}", 'callback_data': f"rob_close_pos:{r['id']}"},
                        {'text': f"🗑 #{r['id']}", 'callback_data': f"rob_del:{r['id']}"},
                    ])
            text = "\n".join(lines)
            ikb_inline = json.dumps({'inline_keyboard': inline_rows}) if inline_rows else None

        reply_kb = json.dumps({'keyboard': [
            [{'text': "➕ Robot Yuklash"}],
            [{'text': "🔙 Sozlamalarga Qaytish"}]
        ], 'resize_keyboard': True})
        await self.send(text, cid=uid, kb=reply_kb)
        if ikb_inline:
            await self.send("🎛 <b>Robot boshqaruvi:</b>", cid=uid, kb=ikb_inline)

    async def _send_users_list(self, uid: str):
        users = self.db.get_all_users()
        if not users:
            await self.send("👥 Hozircha ro'yxatda hech kim yo'q.", cid=uid)
            return
        status_emoji = {'ACTIVE': '✅', 'BLOCKED': '⛔', 'PENDING': '⏳'}
        lines = ["👥 <b>Foydalanuvchilar Ro'yxati</b>\n"]
        admin_set = {str(a) for a in self.admins}
        del_buttons = []
        for i, u_rec in enumerate(users[:40], 1):
            u_id = str(u_rec['user_id'])
            em = status_emoji.get(u_rec['status'], '❓')
            uname = f"@{u_rec['username']}" if u_rec['username'] else u_rec['first_name'] or "Noma'lum"
            lines.append(f"{i}. {em} <code>{u_id}</code> — {uname} [{u_rec['status']}]")
            if u_id not in admin_set:
                short_lbl = (uname[:14] + "…") if len(uname) > 14 else uname
                del_buttons.append({'text': f"🗑 {i}. {short_lbl}", 'callback_data': f"um_del:{u_id}"})
        lines.append(f"\n<i>Jami: {len(users)} ta foydalanuvchi</i>")
        rows = [del_buttons[j:j+2] for j in range(0, len(del_buttons), 2)]
        if del_buttons:
            rows.append([{'text': "🗑 Hammasini O'chirish", 'callback_data': "um_del_all_ask"}])
        kb = json.dumps({'inline_keyboard': rows}) if rows else None
        await self.send("\n".join(lines), cid=uid, kb=kb)

    def _load_sub_plans_list(self) -> list:
        raw = self.db.get_setting("sub_plans_json", "")
        if raw:
            try:
                data = json.loads(raw)
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        return [
            {"code": "1m",   "name": "1 Oy",   "days": 30,  "price": self.db.get_setting("price_1m", "150 000 so'm")},
            {"code": "3m",   "name": "3 Oy",   "days": 90,  "price": self.db.get_setting("price_3m", "400 000 so'm")},
            {"code": "1y",   "name": "1 Yil",  "days": 365, "price": self.db.get_setting("price_1y", "1 200 000 so'm")},
            {"code": "life", "name": "Umrbod", "days": 0,   "price": self.db.get_setting("price_lifetime", "2 500 000 so'm")},
        ]

    def _save_sub_plans_list(self, plans_list: list) -> None:
        self.db.set_setting("sub_plans_json", json.dumps(plans_list, ensure_ascii=False))

    def _get_sub_plans(self) -> dict:
        return {pl["code"]: pl for pl in self._load_sub_plans_list() if pl.get("code")}

    async def _send_sub_admin_settings(self, uid: str):
        card = self.db.get_setting("sub_card_number", "") or "Kiritilmagan"
        owner = self.db.get_setting("sub_card_owner", "") or "Kiritilmagan"
        a_link = self.db.get_setting("admin_link", "@Madaminjon01")
        a_mail = self.db.get_setting("admin_email", "Madaminjonjorayev09@gmail.com")
        plans_list = self._load_sub_plans_list()

        plan_lines = []
        plan_rows = []
        for idx, pl in enumerate(plans_list, 1):
            d_txt = "Umrbod" if int(pl.get("days", 0)) <= 0 else f"{pl['days']} kun"
            plan_lines.append(f"{idx}. <b>{pl['name']}</b> ({d_txt}) — {pl['price']}")
            plan_rows.append([
                {'text': f"✏️ {pl['name']}", 'callback_data': f"sub_plan_edit:{pl['code']}"},
                {'text': f"🗑 {pl['name']}", 'callback_data': f"sub_plan_del:{pl['code']}"},
            ])
        if not plan_lines:
            plan_lines.append("<i>Tariflar yo'q.</i>")

        msg = (
            "💳 <b>OBUNA SOZLAMALARI (ADMIN)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"💳 Karta: <code>{card}</code>\n"
            f"👤 Karta egasi: <b>{owner}</b>\n"
            f"🔗 Admin: {a_link} | ✉️ <code>{a_mail}</code>\n\n"
            "📦 <b>Tariflar:</b>\n" + "\n".join(plan_lines) + "\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Tahrirlash, o'chirish yoki yangi tarif qo'shish uchun tanlang:"
        )
        rows = [
            [{'text': "💳 Karta Raqami", 'callback_data': "sub_cfg:sub_card_number"},
             {'text': "👤 Karta Egasi", 'callback_data': "sub_cfg:sub_card_owner"}],
            [{'text': "🗑 Kartani O'chirish", 'callback_data': "sub_cfg:del_card"}],
            [{'text': "🔗 Admin Link", 'callback_data': "sub_cfg:admin_link"},
             {'text': "✉️ Admin Email", 'callback_data': "sub_cfg:admin_email"}],
            [{'text': "➕ Yangi Tarif Qo'shish", 'callback_data': "sub_plan_add"}],
        ] + plan_rows
        if not plans_list:
            rows.append([{'text': "🔄 Standart Tariflarni Tiklash", 'callback_data': "sub_plan_reset"}])
        await self.send(msg, cid=uid, kb=json.dumps({'inline_keyboard': rows}))

    def _sub_contact_row(self) -> list:
        admin_uname = self.db.get_setting("admin_link", "@Madaminjon01").lstrip("@").strip() or "Madaminjon01"
        return [
            {'text': f"💬 Admin (@{admin_uname})", 'url': f"https://t.me/{admin_uname}"},
            {'text': "✉️ Emailga Yozish", 'callback_data': "sub_contact_email"},
        ]

    async def _send_subscription_menu(self, uid: str):
        plans_list = self._load_sub_plans_list()
        card = self.db.get_setting("sub_card_number", "") or "Admin bilan bog'laning"
        owner = self.db.get_setting("sub_card_owner", "")
        admin_uname = self.db.get_setting("admin_link", "@Madaminjon01").lstrip("@").strip() or "Madaminjon01"
        admin_email = self.db.get_setting("admin_email", "Madaminjonjorayev09@gmail.com")
        card_line = f"💳 Karta: <code>{card}</code>" + (f" ({owner})" if owner else "")

        plan_bullets = "\n".join([f"• <b>{pl['name']}</b> — {pl['price']}" for pl in plans_list]) or "• Hozircha tariflar yo'q"
        text = (
            "💎 <b>MJ TRADING BOT — OBUNA TARIFLARI</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Botdan to'liq foydalanish va signallarni olish uchun obuna tarifini tanlang:\n\n"
            f"{plan_bullets}\n\n"
            f"{card_line}\n\n"
            "<i>Tarifni tanlab to'lov chekini (skrinshot) yuboring. "
            f"Agar botdan javob kelmasa, @{admin_uname} yoki {admin_email} ga murojaat qiling.</i>"
        )
        plan_btns = [
            {'text': f"{pl['name']} ({pl['price']})", 'callback_data': f"sub_plan:{pl['code']}"}
            for pl in plans_list
        ]
        plan_rows = [plan_btns[i:i+2] for i in range(0, len(plan_btns), 2)]
        ikb = {'inline_keyboard': plan_rows + [
            [{'text': "📸 Chek Yuborish", 'callback_data': "sub_send_receipt"}],
            self._sub_contact_row(),
        ]}
        await self.send(text, cid=uid, kb=json.dumps(ikb))

    async def _send_photo_by_id(self, cid: str, file_id: str, caption: str, kb: str = None):
        sess = await self.get_session()
        payload = {
            "chat_id": str(cid),
            "photo": file_id,
            "caption": caption[:1024],
            "parse_mode": "HTML",
        }
        if kb:
            payload["reply_markup"] = kb
        try:
            async with sess.post(f"{self.base}/sendPhoto", proxy=self.proxy, json=payload, timeout=15) as r:
                if r.status != 200:
                    await self.send(caption, cid=cid, kb=kb)
        except Exception:
            await self.send(caption, cid=cid, kb=kb)

    async def _mt5_open_tp_button(self, data: str, uid) -> None:
        """`mt5_open_tp:<hash>:<1|2|3>`: signalni tanlangan TP bilan BITTA bitim qilib ochadi."""
        parts = data.split(":")
        sig_data = self.pending_trade_signals.get(parts[1]) if len(parts) > 1 else None
        if not sig_data:
            await self.send("⚠️ Signal ma'lumotlari eskirgan. Yangi signal kuting.", cid=uid)
            return
        number = int(parts[2]) if len(parts) > 2 and parts[2] in ("1", "2", "3") else 0
        if not number:
            return
        try:
            target_tp = float(sig_data.get(f"tp{number}") or 0)
        except (TypeError, ValueError):
            target_tp = 0.0
        if target_tp <= 0:
            await self.send(f"⚠️ Bu signalda TP{number} yo'q.", cid=uid)
            return
        risk_pct = None if sig_data.get("fixed_lot") else sig_data.get("risk_pct")
        results = self.mt5.open_trade_all_accounts(
            sig_data["symbol"], sig_data["direction"],
            None if risk_pct else sig_data["lot"], sig_data["sl"], target_tp,
            comment=f"Titan 1-Click TP{number}", risk_perc=risk_pct, check_duplicates=True,
        )
        lines, untracked = [], False
        for res in results:
            if res.get("ok"):
                if res.get("is_active", True):
                    self.db.add_mt5_trade(
                        res["ticket"], sig_data["symbol"], sig_data["direction"],
                        res["price"], sig_data["sl"], sig_data["tp1"], target_tp, res["volume"],
                        login=res.get("login"),
                    )
                else:
                    untracked = True
                lines.append(
                    f"✅ Hisob <code>{res.get('login')}</code>: 🎫 <code>#{res['ticket']}</code> | "
                    f"{res['volume']} Lot @ <code>{res['price']}</code> → TP{number} <code>{target_tp:.5g}</code>"
                )
            else:
                lines.append(f"❌ Hisob <code>{res.get('login')}</code>: {res.get('error', 'Xato')}")
        text = f"🚀 <b>MT5 Savdo ({sig_data['symbol']} {sig_data['direction'].upper()}, TP{number}):</b>\n" + "\n".join(lines)
        if untracked:
            text += "\nℹ️ Auto-BU/Partial faqat faol hisobdagi bitimlar uchun ishlaydi."
        await self.send(text, cid=uid)
        await self._flush_risk_alerts()

    async def _mt5_open_split_button(self, data: str, uid) -> None:
        """`mt5_open_split:<hash>`: signalni TP1/TP2/TP3 leglariga bo'lib ochadi.

        TP1 leg o'zi TP1 da yopiladi; TP2/TP3 leglari kuzatuvga yoziladi va TP1 da faqat SL ->
        kirishga o'tadi (`no_partial`: 50% yopilmaydi). Yagona leg (hajm kichik) oddiy bitim.
        """
        parts = data.split(":")
        sig_data = self.pending_trade_signals.get(parts[1]) if len(parts) > 1 else None
        if not sig_data:
            await self.send("⚠️ Signal ma'lumotlari eskirgan. Yangi signal kuting.", cid=uid)
            return
        targets = [("TP1", float(sig_data["tp1"])), ("TP2", float(sig_data["tp2"]))]
        if float(sig_data.get("tp3") or 0) > 0:
            targets.append(("TP3", float(sig_data["tp3"])))
        risk_pct = None if sig_data.get("fixed_lot") else sig_data.get("risk_pct")
        results = self.mt5.open_trade_split_all_accounts(
            sig_data["symbol"], sig_data["direction"],
            None if risk_pct else sig_data["lot"], sig_data["sl"], targets,
            comment="Titan 1-Click", risk_perc=risk_pct, check_duplicates=True,
        )
        lines, untracked = [], False
        for res in results:
            label = res.get("tp_label", "TP")
            if res.get("ok"):
                if res.get("is_active", True):
                    if label != "TP1":
                        self.db.add_mt5_trade(
                            res["ticket"], sig_data["symbol"], sig_data["direction"],
                            res["price"], sig_data["sl"], sig_data["tp1"],
                            float(res.get("tp") or sig_data["tp2"] or sig_data["tp1"]),
                            res["volume"], login=res.get("login"),
                            no_partial=int(res.get("split_count", 1)) > 1,
                        )
                else:
                    untracked = True
                lines.append(
                    f"✅ {label} | Hisob <code>{res.get('login')}</code>: 🎫 <code>#{res['ticket']}</code> | "
                    f"{res['volume']} Lot @ <code>{res['price']}</code> → <code>{float(res.get('tp') or 0):.5g}</code>"
                )
            else:
                lines.append(f"❌ {label} | Hisob <code>{res.get('login')}</code>: {res.get('error', 'Xato')}")
        text = f"🚀 <b>MT5 Savdo, 3 ga bo'lib ({sig_data['symbol']} {sig_data['direction'].upper()}):</b>\n" + "\n".join(lines)
        if untracked:
            text += "\nℹ️ Auto-BU/Partial faqat faol hisobdagi bitimlar uchun ishlaydi."
        await self.send(text, cid=uid)
        await self._flush_risk_alerts()

    async def handle_update(self, u, bs, cfg_full, sess, off_file):
        off = u['update_id']
        m = u.get('message', {})
        cb = u.get('callback_query', {})
        uid = str(cb.get('from', m.get('from', {})).get('id', ''))
        
        try:
            print(f"DEBUG: New Update ID {off}", flush=True)
            if cb: print(f"[CALLBACK] Data: {cb.get('data')} from {uid}", flush=True)
            if m:  print(f"[MESSAGE] Text: {m.get('text')} from {uid}", flush=True)
        except: pass
        
        is_admin = uid in self.admins
        current_state = self.user_states.get(uid)
        sym_list = cfg_full.get('symbols', ["XAU/USD", "BTC/USDT"])
        
        try:
            with open(off_file, 'w') as f: f.write(str(off))
        except: pass

        # ── Foydalanuvchini avtomatik ro'yxatga olish ────────────────────────
        if uid and uid != '':
            user_info = m.get('from', cb.get('from', {})) if cb else m.get('from', {})
            access_mode = self.db.get_setting("access_mode", "PUBLIC")
            default_st = "ACTIVE" if access_mode == "PUBLIC" else "PENDING"
            self.db.register_or_update_user(
                user_id=uid,
                username=user_info.get('username'),
                first_name=user_info.get('first_name'),
                last_name=user_info.get('last_name'),
                default_status=default_st
            )
            if not is_admin:
                user_status = self.db.get_user_status(uid)
                if user_status == 'BLOCKED':
                    admin_link = self.db.get_setting("admin_link", "@Madaminjon01")
                    admin_email = self.db.get_setting("admin_email", "Madaminjonjorayev09@gmail.com")
                    if cb and cb.get('data') == 'sub_contact_email':
                        try:
                            await sess.post(f"{self.base}/answerCallbackQuery", proxy=self.proxy, json={"callback_query_id": cb['id']}, timeout=5)
                        except Exception:
                            pass
                        await self.send(
                            f"📩 <b>Admin bilan bog'lanish:</b>\n\n"
                            f"• Telegram: {admin_link}\n"
                            f"• Email: <code>{admin_email}</code>\n\n"
                            f"<i>Savolingiz yoki murojaatingizni shu manzillarga yuborishingiz mumkin.</i>",
                            cid=uid
                        )
                        return off
                    extra_text = self.db.get_setting("blocked_message_extra", "")
                    deny_msg = (
                        "⛔ <b>Sizning hisobingiz bloklangan.</b>\n\n"
                        f"Murojaat uchun: {admin_link} | <code>{admin_email}</code>"
                    )
                    if extra_text:
                        deny_msg += f"\n\n{extra_text}"
                    await self.send(deny_msg, cid=uid, kb=json.dumps({'inline_keyboard': [self._sub_contact_row()]}))
                    return off

                has_sub = self.db.has_active_subscription(uid) if access_mode == 'RESTRICTED' else True
                cb_data_tmp = cb.get('data', '') if cb else ''
                is_sub_flow = (
                    cb_data_tmp.startswith("sub_")
                    or current_state == "wait_sub_receipt"
                )
                if access_mode == 'RESTRICTED' and not has_sub and not is_sub_flow:
                    await self._send_subscription_menu(uid)
                    return off

        # Text to Callback Adapter (Sozlamalar menyusi uchun)
        t = str(m.get('text', ''))
        if not cb:
            text_to_cb = {
                "🪙 Instrumentlar": "sym_list",
                "⏱ Taymfreym": "tf_menu",
                "💰 Risk %": "risk_menu",
                "⚙️ Sifat": "qual_menu",
                "📊 Statistika (Win-rate)": "stat_winrate",
                "⚖️ Balans": "set_balance_menu",
                "📋 Bugungi Signallar": "today_signals",
                "📈 Oylik P&L": "monthly_pnl",
                "📜 Signal Tarixi": "signal_history",
                "🔔 Price Alert": "alert_list",
                "🌍 Vaqt Zonasi": "tz_menu",
                "🤖 AI Xulosa: 🟢 YOQ": "toggle_ai_review",
                "🤖 AI Xulosa: 🔴 O'CH": "toggle_ai_review",
                "🧠 Provider: 🟢 GEMINI": "toggle_ai_provider",
                "🧠 Provider: 🟣 CLAUDE": "toggle_ai_provider",

                # SIFAT
                "🟢 Sifat: 30%": "setqual_30.0",
                "🟡 Sifat: 50%": "setqual_50.0",
                "🟠 Sifat: 75%": "setqual_75.0",
                "🔴 Sifat: 90%": "setqual_90.0",
                "🗑 Statistikani tozalash": "clear_stats_confirm",
                "✔️ Ha, o'chirish": "clear_stats_yes",
                
                # RISK
                "💰 Risk: 0.5%": "risk_0.5",
                "💰 Risk: 1.0%": "risk_1.0",
                "💰 Risk: 2.0%": "risk_2.0",
                "💰 Risk: 3.0%": "risk_3.0",
                "💰 Risk: 5.0%": "risk_5.0",
                
                # TAYMFREYM
                "⏱ Taymfreym: 5m": "tf_5m",
                "⏱ Taymfreym: 15m": "tf_15m",
                "⏱ Taymfreym: 1h": "tf_1h",
                "⏱ Taymfreym: 4h": "tf_4h",
                
                # INSTRUMENTLAR
                "➕ Qo'shish": "sym_add",
                "❌ O'chirish": "sym_rem",
                
                # SMC TRENER
                "📚 Mavzuli Darslar": "mentor_lessons",
                "🌐 Jonli Misollar": "mentor_live_examples",
                "❓ Erkin Savol-Javob": "mentor_qa",
                "🚪 Chiqish": "mentor_exit",

                # VAQT ZONASI
                "🇺🇿 UTC+5 (UZT)": "tz_set:5",
                "🇹🇷 UTC+3 (MSK)": "tz_set:3",
                "🇦🇪 UTC+2 (EET)": "tz_set:2",
                "🇦🇪 UTC+0 (GMT)": "tz_set:0",
                "🇦🇪 UTC+8 (SGT)": "tz_set:8",
                
                # ALERTLAR
                "➡️ Yangi Alert": "alert_add",
                "➕ Yangi Alert": "alert_add",
                "🗑 Hammasini O'chir": "alert_clear",
            }
            if t in text_to_cb:
                cb = {'id': 'fake_id', 'data': text_to_cb[t], 'from': {'id': uid}}
            elif t.startswith("❌ O'chirish: "):
                sym_name = t.replace("❌ O'chirish: ", "")
                cb = {'id': 'fake_id', 'data': f"sym_del:{sym_name}", 'from': {'id': uid}}
            elif t.startswith("🔍 Tahlil: "):
                parts = t.replace("🔍 Tahlil: ", "").split(" (")
                sym_name = parts[0]
                type_ai = parts[1].replace(")", "").lower()
                cb = {'id': 'fake_id', 'data': f"ai_{type_ai}:{sym_name}", 'from': {'id': uid}}
            elif t.startswith("🌍 TZ: "):
                tz = t.replace("🌍 TZ: ", "").split(" (")[0].replace("UTC+", "")
                cb = {'id': 'fake_id', 'data': f"tz_set:{tz}", 'from': {'id': uid}}

        # ── KEYBOARD LAYOUTS ────────────────────────────────────────────────
        ADMIN_KB = {'keyboard': [
            [{'text': "\U0001F4CA Texnik Tahlil"}, {'text': "\U0001F310 Fundamental"}],
            [{'text': "\U0001F468\u200D\U0001F3EB Jonli SMC Trener"}, {'text': "\U0001F4AC AI Chat Assistant"}],
            [{'text': "\u26A1 Scalping AI"}, {'text': "\U0001F4C8 Hisobot (Analytics)"}],
            [{'text': "\u2699\uFE0F Sozlamalar"}, {'text': "\u2696\uFE0F Risk Status"}],
            [{'text': "\U0001F4D6 Qo'llanma"}, {'text': "\U0001F9EA Test Signal"}],
            [{'text': "\U0001F6A8 PANIC CLOSE ALL"}, {'text': "\U0001F4E1 Kanal Analizi"}]
        ], 'resize_keyboard': True}

        USER_KB = {'keyboard': [
            [{'text': "\U0001F4CA Texnik Tahlil"}, {'text': "\U0001F310 Fundamental"}],
            [{'text': "\U0001F468\u200D\U0001F3EB Jonli SMC Trener"}, {'text': "\U0001F4AC AI Chat Assistant"}],
            [{'text': "\U0001F4C8 Hisobot (Analytics)"}, {'text': "\U0001F4D6 Qo'llanma"}]
        ], 'resize_keyboard': True}

        KB = json.dumps(ADMIN_KB if is_admin else USER_KB)

        if t == "🔙 Asosiy Menyu":
            self.user_states.pop(uid, None)
            await self.send("🔙 Asosiy menyu", cid=uid, kb=KB)
            return off

        # ── CALLBACK QUERIES ─────────────────────────────────────────────────
        if cb:
            d = cb['data']
            try: await sess.post(f"{self.base}/answerCallbackQuery", proxy=self.proxy, json={'callback_query_id': cb['id']}, timeout=5)
            except: pass

            if d == "sub_plan_add" and is_admin:
                self.user_states[uid] = "wait_sub_plan_add"
                await self.send(
                    "➕ <b>Yangi tarif qo'shish</b>\n\n"
                    "Quyidagi formatda yozing: <code>Nomi | Kunlar soni | Narxi</code>\n"
                    "Masalan: <code>6 Oy | 180 | 700 000 so'm</code>\n"
                    "<i>(Umrbod uchun kunlar sonini 0 yozing; bekor qilish uchun /cancel)</i>",
                    cid=uid
                )
                return off

            elif d.startswith("sub_plan_edit:") and is_admin:
                code = d.replace("sub_plan_edit:", "").strip()
                pl = self._get_sub_plans().get(code)
                if not pl:
                    await self.send("❌ Tarif topilmadi.", cid=uid)
                    return off
                self.temp_data[uid] = {"edit_plan_code": code}
                self.user_states[uid] = "wait_sub_plan_edit"
                await self.send(
                    f"✏️ <b>Tarifni tahrirlash: {pl['name']}</b>\n"
                    f"Hozirgi: <code>{pl['name']} | {pl['days']} | {pl['price']}</code>\n\n"
                    f"Yangi ma'lumotni <code>Nomi | Kunlar | Narxi</code> formatida yozing\n"
                    f"(yoki faqat yangi narxni yozing, masalan: <code>200 000 so'm</code>):",
                    cid=uid
                )
                return off

            elif d.startswith("sub_plan_del:") and is_admin:
                code = d.replace("sub_plan_del:", "").strip()
                plans_list = self._load_sub_plans_list()
                new_list = [pl for pl in plans_list if pl.get("code") != code]
                self._save_sub_plans_list(new_list)
                await self.send("🗑 Tarif o'chirildi.", cid=uid)
                await self._send_sub_admin_settings(uid)
                return off

            elif d == "sub_plan_reset" and is_admin:
                self.db.set_setting("sub_plans_json", "")
                await self.send("🔄 Standart tariflar tiklandi.", cid=uid)
                await self._send_sub_admin_settings(uid)
                return off

            elif d.startswith("sub_cfg:") and is_admin:
                key = d.replace("sub_cfg:", "").strip()
                if key == "del_card":
                    self.db.set_setting("sub_card_number", "")
                    self.db.set_setting("sub_card_owner", "")
                    await self.send("🗑 Karta raqami va egasi o'chirildi.", cid=uid)
                    await self._send_sub_admin_settings(uid)
                    return off
                labels = {
                    "sub_card_number": "Yangi karta raqamini kiriting (masalan: <code>8600 1234 5678 9012</code>):",
                    "sub_card_owner": "Karta egasining ism-familiyasini kiriting:",
                    "price_1m": "1 Oylik tarif narxini kiriting (masalan: <code>150 000 so'm</code>):",
                    "price_3m": "3 Oylik tarif narxini kiriting (masalan: <code>400 000 so'm</code>):",
                    "price_1y": "1 Yillik tarif narxini kiriting (masalan: <code>1 200 000 so'm</code>):",
                    "price_lifetime": "Umrbod tarif narxini kiriting (masalan: <code>2 500 000 so'm</code>):",
                    "admin_link": "Admin Telegram username ni kiriting (masalan: <code>@Madaminjon01</code>):",
                    "admin_email": "Admin Email manzilini kiriting:",
                }
                self.temp_data[uid] = {"sub_cfg_key": key}
                self.user_states[uid] = "wait_sub_cfg"
                await self.send(labels.get(key, "Yangi qiymatni kiriting:") + "\n<i>(Bekor qilish uchun /cancel yozing)</i>", cid=uid)
                return off

            elif d.startswith("mt5_poslim:") and is_admin:
                raw_limit = d.split(":", 1)[1]
                ok_lim, msg_lim = risk_settings.set_value(self.db, "max_pos_per_symbol", raw_limit)
                if ok_lim:
                    await self.send(
                        f"✅ Instrument limiti: <b>{self.pos_limit_label(raw_limit)}</b>\n"
                        f"<i>Bitta instrument + yo'nalishda shuncha ochiq pozitsiyadan keyin yangi kirish bloklanadi.</i>",
                        cid=uid
                    )
                    await self._send_mt5_menu(uid)
                else:
                    await self.send(f"❌ {html.escape(msg_lim)}", cid=uid)
                return off

            elif d.startswith(("mt5_wk_dd:", "mt5_tot_dd:", "mt5_max_pos:")) and is_admin:
                prefix_lim, raw_lim = d.split(":", 1)
                alias_lim = {
                    "mt5_wk_dd": "weekly_dd", "mt5_tot_dd": "total_dd", "mt5_max_pos": "max_pos",
                }[prefix_lim]
                ok_lim, msg_lim = risk_settings.set_value(self.db, alias_lim, raw_lim)
                if ok_lim:
                    await self.send(self._risk_limit_confirmation(alias_lim), cid=uid)
                    await self._send_mt5_menu(uid)
                else:
                    await self.send(f"❌ {html.escape(msg_lim)}", cid=uid)
                return off

            elif d.startswith("mt5_dtpsl:") and is_admin:
                try:
                    _, tp_s, sl_s = d.split(":")
                    tp_v, sl_v = float(tp_s), float(sl_s)
                    self.db.set_setting("mt5_dollar_tp", str(tp_v))
                    self.db.set_setting("mt5_dollar_sl", str(sl_v))
                    if tp_v == 0 and sl_v == 0:
                        await self.send("🔴 Dollar bo'yicha TP/SL o'chirildi (odatiy SMC TP/SL ishlaydi).", cid=uid)
                    else:
                        await self.send(f"✅ Dollar bo'yicha sozlandi: <b>TP ${tp_v:g} | SL ${sl_v:g}</b>", cid=uid)
                    await self._send_mt5_menu(uid)
                except Exception as e:
                    await self.send(f"❌ Xato: {e}", cid=uid)
                return off

            elif d == "mt5_dtpsl_custom" and is_admin:
                self.user_states[uid] = "wait_mt5_dtpsl"
                await self.send(
                    "✍️ <b>TP</b> va <b>SL</b> summasini dollarda bo'sh joy bilan yozing:\n"
                    "Masalan: <code>2 1</code> (TP $2, SL $1) yoki <code>2 0</code> (faqat TP $2)\n"
                    "<i>(O'chirish uchun 0 0 yozing)</i>",
                    cid=uid
                )
                return off


            if d.startswith("um_del:") and is_admin:
                target_uid = d.replace("um_del:", "").strip()
                if target_uid in {str(a) for a in self.admins}:
                    await self.send("⚠️ Admin hisobini o'chirib bo'lmaydi.", cid=uid)
                    return off
                self.db.delete_user(target_uid)
                self.user_states.pop(target_uid, None)
                self.temp_data.pop(target_uid, None)
                await self.send(
                    f"🗑 Foydalanuvchi <code>{target_uid}</code> o'chirildi.\n"
                    f"<i>Qayta /start bossa, obuna tizimiga yangidan kiradi.</i>",
                    cid=uid
                )
                await self._send_users_list(uid)
                return off

            elif d == "um_del_all_ask" and is_admin:
                kb_conf = json.dumps({'inline_keyboard': [[
                    {'text': "✅ Ha, Hammasini O'chirish", 'callback_data': "um_del_all_confirm"},
                    {'text': "❌ Bekor Qilish", 'callback_data': "um_del_cancel"},
                ]]})
                await self.send(
                    "⚠️ <b>Diqqat!</b> Adminlardan tashqari <b>barcha foydalanuvchilar</b> ro'yxatdan o'chiriladi.\n"
                    "O'chirilganlar qayta /start bossa, obuna tizimiga yangidan kiradi. Tasdiqlaysizmi?",
                    cid=uid, kb=kb_conf
                )
                return off

            elif d == "um_del_all_confirm" and is_admin:
                admin_set = {str(a) for a in self.admins}
                deleted_cnt = self.db.delete_all_users(exclude_ids=list(admin_set))
                for k in list(self.user_states.keys()):
                    if str(k) not in admin_set:
                        self.user_states.pop(k, None)
                for k in list(self.temp_data.keys()):
                    if str(k) not in admin_set:
                        self.temp_data.pop(k, None)
                await self.send(
                    f"🗑 Jami <b>{deleted_cnt} ta</b> foydalanuvchi o'chirildi.\n"
                    f"<i>Qayta /start bosganlar obuna tizimiga yangidan kiradi.</i>",
                    cid=uid
                )
                return off

            elif d == "um_del_cancel" and is_admin:
                await self._send_users_list(uid)
                return off

            # ── OBUNA TARIFLARI VA ADMIN TASDIQLASH ──
            if d.startswith("sub_plan:"):
                code = d.replace("sub_plan:", "")
                plans = self._get_sub_plans()
                pl = plans.get(code)
                if not pl:
                    await self.send("❌ Tarif topilmadi.", cid=uid)
                    return off
                self.temp_data[uid] = {"sub_plan_code": code}
                self.user_states[uid] = "wait_sub_receipt"
                card = self.db.get_setting("sub_card_number", "Admin bilan bog'laning")
                owner = self.db.get_setting("sub_card_owner", "")
                card_line = f"💳 Karta: <code>{card}</code>" + (f" ({owner})" if owner else "")
                kb_sub = {'inline_keyboard': [
                    [{'text': "🔙 Tariflarga Qaytish", 'callback_data': "sub_menu"}],
                    self._sub_contact_row(),
                ]}
                await self.send(
                    f"✅ Tanlangan tarif: <b>{pl['name']}</b> — <b>{pl['price']}</b>\n"
                    f"{card_line}\n\n"
                    f"📸 To'lovni amalga oshirib, <b>chek rasmini (skrinshot)</b> shu chatga yuboring.\n"
                    f"<i>(Bekor qilish uchun /cancel yozing)</i>",
                    cid=uid, kb=json.dumps(kb_sub)
                )
                return off

            elif d == "sub_menu":
                self.user_states.pop(uid, None)
                await self._send_subscription_menu(uid)
                return off

            elif d == "sub_send_receipt":
                if not self.temp_data.get(uid, {}).get("sub_plan_code"):
                    plans = self._get_sub_plans()
                    first_code = next(iter(plans), "1m")
                    self.temp_data[uid] = {"sub_plan_code": first_code}
                self.user_states[uid] = "wait_sub_receipt"
                await self.send(
                    "📸 To'lov chekining <b>skrinshotini</b> shu chatga yuboring.\n"
                    "<i>(Tarifni o'zgartirish uchun /start bosing)</i>",
                    cid=uid, kb=json.dumps({'inline_keyboard': [self._sub_contact_row()]})
                )
                return off

            elif d == "sub_contact_email":
                admin_uname = self.db.get_setting("admin_link", "@Madaminjon01").lstrip("@").strip() or "Madaminjon01"
                admin_email = self.db.get_setting("admin_email", "Madaminjonjorayev09@gmail.com")
                await self.send(
                    f"📩 <b>Admin bilan bog'lanish:</b>\n\n"
                    f"• Telegram: @{admin_uname}\n"
                    f"• Email: <code>{admin_email}</code>\n\n"
                    f"<i>To'lov cheki yoki savolingizni shu manzillarga yuborishingiz mumkin.</i>",
                    cid=uid
                )
                return off

            elif d.startswith("sub_ok:") and is_admin:
                pay_id = int(d.replace("sub_ok:", ""))
                pay = self.db.get_sub_payment(pay_id)
                if not pay:
                    await self.send("❌ To'lov topilmadi.", cid=uid)
                    return off
                if pay["status"] != "PENDING":
                    await self.send(f"ℹ️ To'lov #{pay_id} allaqachon ko'rib chiqilgan ({pay['status']}).", cid=uid)
                    return off
                exp_str = self.db.activate_subscription(pay["user_id"], pay["plan_name"], pay["plan_days"])
                self.db.update_sub_payment_status(pay_id, "APPROVED")
                await self.send(
                    f"✅ <b>To'lov #{pay_id} tasdiqlandi!</b>\n"
                    f"👤 Mijoz ID: <code>{pay['user_id']}</code> | Tarif: <b>{pay['plan_name']}</b>\n"
                    f"📅 Muddati: <b>{exp_str}</b>",
                    cid=uid
                )
                client_kb = json.dumps(ADMIN_KB if pay["user_id"] in self.admins else USER_KB)
                await self.send(
                    f"🎉 <b>Obunangiz faollashtirildi!</b>\n\n"
                    f"📦 Tarif: <b>{pay['plan_name']}</b>\n"
                    f"📅 Amal qilish muddati: <b>{exp_str}</b>\n\n"
                    f"Botdan to'liq foydalanishingiz mumkin!",
                    cid=pay["user_id"], kb=client_kb
                )
                return off

            elif d.startswith("sub_no:") and is_admin:
                pay_id = int(d.replace("sub_no:", ""))
                pay = self.db.get_sub_payment(pay_id)
                if not pay:
                    await self.send("❌ To'lov topilmadi.", cid=uid)
                    return off
                if pay["status"] != "PENDING":
                    await self.send(f"ℹ️ To'lov #{pay_id} allaqachon ko'rib chiqilgan ({pay['status']}).", cid=uid)
                    return off
                self.db.update_sub_payment_status(pay_id, "REJECTED")
                await self.send(f"❌ To'lov #{pay_id} (<code>{pay['user_id']}</code>) rad etildi.", cid=uid)
                await self.send(
                    "❌ <b>To'lovingiz rad etildi.</b>\n"
                    "Chek noto'g'ri yoki tushunarsiz bo'lishi mumkin. Qayta urinib ko'ring yoki admin bilan bog'laning.",
                    cid=pay["user_id"],
                    kb=json.dumps({'inline_keyboard': [self._sub_contact_row()]})
                )
                return off

            # ── Signal tugmalari: TP1/TP2/TP3 alohida yoki "3 ga bo'lib ochish" ──
            if d.startswith("mt5_open_tp:") and is_admin:
                await self._mt5_open_tp_button(d, uid)
                return off
            if d.startswith("mt5_open_split:") and is_admin:
                await self._mt5_open_split_button(d, uid)
                return off

            # ── MT5 1-bosishda Savdo Ochish, BU, Yopish ──
            if d.startswith("mt5_open:") and is_admin:
                sig_hash = d.replace("mt5_open:", "")
                sig_data = self.pending_trade_signals.get(sig_hash)
                if not sig_data:
                    await self.send("⚠️ Signal ma'lumotlari eskirgan. Yangi signal kuting.", cid=uid)
                    return off
                target_tp = sig_data.get("tp2") or sig_data.get("tp1")
                # risk_pct bor bo'lsa, HAR hisobga o'z kapitaliga mos lot hisoblanadi.
                # "fixed_lot" (masalan Test Signal 0.01) bo'lsa, berilgan lot ishlatiladi,
                # lekin risk himoyasi (mt5_max_risk_pct) baribir tekshiradi.
                risk_pct = None if sig_data.get("fixed_lot") else sig_data.get("risk_pct")
                results = self.mt5.open_trade_all_accounts(
                    sig_data["symbol"], sig_data["direction"],
                    None if risk_pct else sig_data["lot"], sig_data["sl"], target_tp,
                    comment="Titan 1-Click", risk_perc=risk_pct,
                    check_duplicates=True
                )
                ok_lines = []
                err_lines = []
                untracked = False
                for res in results:
                    if res.get("ok"):
                        # Monitor (Auto-BU/Partial) faqat faol hisobni ko'radi
                        if res.get("is_active", True):
                            self.db.add_mt5_trade(
                                res["ticket"], sig_data["symbol"], sig_data["direction"],
                                res["price"], sig_data["sl"], sig_data["tp1"], target_tp, res["volume"],
                                login=res.get("login")
                            )
                        else:
                            untracked = True
                        ok_lines.append(
                            f"✅ Hisob <code>{res.get('login')}</code>: 🎫 <code>#{res['ticket']}</code> | {res['volume']} Lot @ <code>{res['price']}</code>"
                        )
                    else:
                        err_lines.append(f"❌ Hisob <code>{res.get('login')}</code>: {res.get('error', 'Xato')}")
                summary_msg = f"🚀 <b>MT5 Savdo Natijasi ({sig_data['symbol']} {sig_data['direction'].upper()}):</b>\n" + "\n".join(ok_lines + err_lines)
                if untracked:
                    summary_msg += "\nℹ️ Auto-BU/Partial faqat faol hisobdagi bitimlar uchun ishlaydi."
                await self.send(summary_msg, cid=uid)
                await self._flush_risk_alerts()
                return off

            elif d.startswith("rob_start:") and is_admin:
                rid = int(d.replace("rob_start:", ""))
                ok, msg = self.robots.start_python_robot(rid)
                await self.send(msg, cid=uid)
                return off

            elif d.startswith("rob_stop:") and is_admin:
                rid = int(d.replace("rob_stop:", ""))
                ok, msg = self.robots.stop_python_robot(rid)
                await self.send(msg, cid=uid)
                return off

            elif d.startswith("rob_logs:") and is_admin:
                rid = int(d.replace("rob_logs:", ""))
                logs = self.robots.get_robot_logs(rid)
                await self.send(f"📄 <b>Robot #{rid} loglari:</b>\n<pre>{logs[-3000:]}</pre>", cid=uid)
                return off

            elif d.startswith("rob_stat:") and is_admin:
                rid = int(d.replace("rob_stat:", ""))
                rob = self.robots.get_robot(rid)
                if not rob:
                    await self.send("❌ Robot topilmadi.", cid=uid)
                    return off
                open_pos = self.mt5.get_positions_by_magic(rob["magic"])
                flt_pnl = sum(p["profit"] for p in open_pos)
                pos_lines = []
                for p in open_pos[:10]:
                    p_icon = "🟢" if p["type"] == "BUY" else "🔴"
                    pos_lines.append(
                        f"   {p_icon} <b>{p['symbol']}</b> {p['type']} {p['volume']} Lot | Kirish: <code>{p['price_open']}</code> | <b>${p['profit']:+.2f}</b>"
                    )
                pos_block = "\n" + "\n".join(pos_lines) if pos_lines else "\n   ⏳ Ushbu magic bo'yicha ochiq bitim yo'q."
                hist = self.mt5.get_deals_summary_by_magic(rob["magic"], days=7)
                wr = f"{(hist['wins'] / hist['trades'] * 100):.0f}%" if hist["trades"] else "0%"
                await self.send(
                    f"📊 <b>ROBOT #{rob['id']} NAZORATI: {rob['name']}</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"🔖 Tur: <b>{rob['type']}</b> | Magic: <code>{rob['magic']}</code>\n"
                    f"⚙️ Holat: <b>{rob['status']}</b> | Juftlik: {rob['symbol']} ({rob['timeframe']})\n\n"
                    f"📈 <b>MT5 Ochiq Bitimlar:</b> {len(open_pos)} ta (P&L: <b>${flt_pnl:+,.2f}</b>){pos_block}\n\n"
                    f"📅 <b>Oxirgi 7 kun:</b> {hist['trades']} ta yopiq bitim | Win-rate: <b>{wr}</b> | Sof P&L: <b>${hist['profit']:+,.2f}</b>",
                    cid=uid
                )
                return off

            elif d.startswith("rob_toggle:") and is_admin:
                rid = int(d.replace("rob_toggle:", ""))
                ok, msg = self.robots.toggle_ea_status(rid)
                await self.send(msg, cid=uid)
                await self._send_robots_menu(uid)
                return off

            elif d.startswith("rob_close_pos:") and is_admin:
                rid = int(d.replace("rob_close_pos:", ""))
                rob = self.robots.get_robot(rid)
                if not rob:
                    await self.send("❌ Robot topilmadi.", cid=uid)
                    return off
                ok, msg = self.mt5.close_positions_by_magic(rob["magic"])
                await self.send(msg, cid=uid)
                return off

            elif d.startswith("rob_del:") and is_admin:
                rid = int(d.replace("rob_del:", ""))
                ok, msg = self.robots.delete_robot(rid)
                await self.send(msg, cid=uid)
                await self._send_robots_menu(uid)
                return off

            elif d == "mt5_acc_list" and is_admin:
                await self._send_mt5_menu(uid)
                return off

            elif d == "mt5_acc_add" and is_admin:
                self.user_states[uid] = "wait_mt5_login"
                await self.send("🔑 <b>Yangi MT5 Hisob Qo'shish</b>\n\n1/4-qadam: <b>Login (hisob raqami)</b> ni kiriting:\n<i>(Bekor qilish uchun /cancel yozing)</i>", cid=uid)
                return off

            elif d == "mt5_acc_all" and is_admin:
                await self.send("⏳ Barcha saqlangan hisoblar tekshirilmoqda...", cid=uid)
                summ = self.mt5.get_all_accounts_summary()
                lines = ["🌐 <b>BARCHA MT5 HISOBLAR HOLATI</b>\n━━━━━━━━━━━━━━━━━━━━"]
                for item in summ["accounts"]:
                    rec = item["record"]
                    if item.get("connected"):
                        st_ic = "🟢" if rec.get("is_active") else "🔵"
                        lines.append(
                            f"{st_ic} <b>#{rec['id']} {rec['login']}</b> [{item['trade_mode']}]\n"
                            f"   Balans: <b>${item['balance']:,.2f}</b> | Equity: <b>${item['equity']:,.2f}</b> | P&L: <b>${item['profit']:+,.2f}</b> | Bitim: {item['positions_count']} ta"
                        )
                    else:
                        lines.append(f"🔴 <b>#{rec['id']} {rec['login']}</b> ({rec['server']}): Ulanmadi")
                lines.append(
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"💰 <b>Jami Balans:</b> ${summ['total_balance']:,.2f}\n"
                    f"📈 <b>Jami Equity:</b> ${summ['total_equity']:,.2f}\n"
                    f"📊 <b>Jami Floating P&L:</b> ${summ['total_profit']:+,.2f} | 📌 Bitimlar: {summ['total_positions']} ta"
                )
                kb = {'inline_keyboard': [[{'text': "🔙 Hisoblar Ro'yxati", 'callback_data': "mt5_acc_list"}]]}
                await self.send("\n".join(lines), cid=uid, kb=json.dumps(kb))
                return off

            elif d.startswith("mt5_acc_view:") and is_admin:
                acc_id = int(d.replace("mt5_acc_view:", ""))
                await self._send_account_dashboard(uid, acc_id)
                return off

            elif d.startswith("mt5_acc_pos:") and is_admin:
                acc_id = int(d.replace("mt5_acc_pos:", ""))
                await self._send_account_positions(uid, acc_id)
                return off

            elif d.startswith("mt5_acc_pro:") and is_admin:
                acc_id = int(d.replace("mt5_acc_pro:", ""))
                await self._send_account_pro_stats(uid, acc_id)
                return off

            elif d.startswith("mt5_acc_activate:") and is_admin:
                acc_id = int(d.replace("mt5_acc_activate:", ""))
                ok, msg = self.mt5.connect_account(acc_id, set_active=True)
                await self.send(f"{'✅' if ok else '❌'} {msg}", cid=uid)
                await self._send_account_dashboard(uid, acc_id)
                return off

            elif d.startswith("mt5_acc_autocopy:") and is_admin:
                acc_id = int(d.replace("mt5_acc_autocopy:", ""))
                ok, val = self.mt5.toggle_auto_copy(acc_id)
                if ok:
                    await self.send(f"🤖 Hisob #{acc_id} uchun Auto-Copy: <b>{'🟢 YOQILDI' if val else '🔴 O‘CHIRILDI'}</b>", cid=uid)
                await self._send_account_dashboard(uid, acc_id)
                return off

            elif d.startswith("mt5_acc_path:") and is_admin:
                acc_id = int(d.replace("mt5_acc_path:", ""))
                self.temp_data[uid] = {"edit_acc_id": acc_id}
                self.user_states[uid] = "wait_mt5_acc_path"
                await self.send(
                    f"📁 <b>Hisob #{acc_id} uchun MT5 terminal yo'lini kiriting:</b>\n"
                    f"Masalan: <code>C:\\Program Files\\XMGlobal MT5\\terminal64.exe</code>\n"
                    f"<i>(Standart terminalga qaytarish uchun <code>/skip</code> yozing)</i>",
                    cid=uid
                )
                return off

            elif d.startswith("mt5_acc_del:") and is_admin:
                acc_id = int(d.replace("mt5_acc_del:", ""))
                rec = self.mt5.get_account_record(acc_id)
                if not rec:
                    await self.send("❌ Hisob topilmadi.", cid=uid)
                    return off
                kb = {'inline_keyboard': [
                    [{'text': "✅ Ha, o'chirilsin", 'callback_data': f"mt5_acc_del_ok:{acc_id}"},
                     {'text': "❌ Bekor qilish", 'callback_data': f"mt5_acc_view:{acc_id}"}]
                ]}
                await self.send(f"⚠️ <b>#{rec['id']} {rec['login']} ({rec['server']})</b> hisobini ro'yxatdan o'chirishni tasdiqlaysizmi?", cid=uid, kb=json.dumps(kb))
                return off

            elif d.startswith("mt5_acc_del_ok:") and is_admin:
                acc_id = int(d.replace("mt5_acc_del_ok:", ""))
                ok, msg = self.mt5.delete_account(acc_id)
                await self.send(msg, cid=uid)
                await self._send_mt5_menu(uid)
                return off

            elif d.startswith("mt5_acc_bu:") and is_admin:
                _, acc_s, tkt_s = d.split(":")
                acc_id, ticket = int(acc_s), int(tkt_s)
                with self.mt5.account_session(acc_id) as (conn_ok, conn_msg):
                    ok, msg = self.mt5.move_to_breakeven(ticket) if conn_ok else (False, conn_msg)
                await self.send(msg, cid=uid)
                await self._send_account_positions(uid, acc_id)
                return off

            elif d.startswith("mt5_acc_close:") and is_admin:
                _, acc_s, tkt_s = d.split(":")
                acc_id, ticket = int(acc_s), int(tkt_s)
                with self.mt5.account_session(acc_id) as (conn_ok, conn_msg):
                    ok, msg = self.mt5.close_position(ticket) if conn_ok else (False, conn_msg)
                await self.send(msg, cid=uid)
                await self._send_account_positions(uid, acc_id)
                return off

            elif d.startswith("mt5_bu:") and is_admin:
                ticket = int(d.replace("mt5_bu:", ""))
                ok, msg = self.mt5.move_to_breakeven(ticket)
                await self.send(f"{'🛡' if ok else '❌'} {msg}", cid=uid)
                return off

            elif d.startswith("mt5_close:") and is_admin:
                ticket = int(d.replace("mt5_close:", ""))
                ok, msg = self.mt5.close_position(ticket)
                if ok:
                    self.db.delete_mt5_trade(ticket, login=self.mt5.connected_login())
                await self.send(f"{'✅' if ok else '❌'} {msg}", cid=uid)
                return off

            # Trener modullari
            if d.startswith("mentor_"):
                if d == "mentor_exit":
                    self.user_states.pop(uid, None)
                    self.user_modules.pop(uid, None)
                    await self.send("🚪 Trener rejimidan chiqdingiz.", cid=uid, kb=KB)
                else:
                    self.user_states[uid] = "in_session"
                    self.user_modules[uid] = d
                    texts = {
                        "mentor_lessons": "📚 <b>Mavzuli Darslar</b> faollashdi.\n\nQaysi mavzudan boshlaymiz?",
                        "mentor_live_examples": "🌐 <b>Jonli Misollar</b> faollashdi.\n\nSavolingizni yo'llang:",
                        "mentor_qa": "❓ <b>Erkin Savol-Javob</b> faollashdi.\n\nSMC bo'yicha savolingizni bering:"
                    }
                    await self.send(texts.get(d, "Trener faol."), cid=uid)

            elif d.startswith("sig_tp:") or d.startswith("sig_sl:") or d.startswith("sig_skip:"):
                parts = d.split(":")
                result_type = parts[0].replace("sig_", "")
                sig_id = parts[1] if len(parts) > 1 else "?"
                sym = parts[2] if len(parts) > 2 else "?"
                result_map = {
                    "tp":   ("✅ TP",  "Tabriklaymiz! Take Profit urdi."),
                    "sl":   ("❌ SL",  "Zarar qayd qilindi. Risk menejmenti davom etadi."),
                    "skip": ("⏭ Skip", "Signal o'tkazib yuborildi.")
                }
                label, comment = result_map.get(result_type, ("?", ""))
                try:
                    self.db.mark_signal_result(sig_id, result_type)
                except Exception: pass
                await self.send(
                    f"{label} — <b>{sym}</b>\n{comment}\n\n"
                    f"<i>Natija qayd qilindi. Statistika yangilandi.</i>",
                    cid=uid
                )

            elif d.startswith("ai_") or d.startswith("analyze:"):
                prefix = "ai_" if d.startswith("ai_") else "analyze:"
                try:
                    data_parts = d.replace(prefix, "").split(":")
                    t_type = data_parts[0]
                    sym = data_parts[1] if len(data_parts) > 1 else "BTC/USDT"
                    if t_type == "scalping" and not is_admin:
                        await sess.post(f"{self.base}/answerCallbackQuery", json={
                            'callback_query_id': cb['id'], 'text': "❌ Scalping faqat adminlar uchun.", 'show_alert': True})
                        return off
                    with self.lock: bs['ai_requests'].append({
                        'type': t_type, 'symbol': sym, 
                        'chat_id': uid, 'text': f"{sym} uchun {t_type.upper()} tahlil ber.", 'image': None
                    })
                    await self.send(f"⏳ <i>{sym} uchun {t_type.upper()} tahlili tayyorlanmoqda...</i>", cid=uid)
                except Exception as e:
                    logger.error(f"AI Callback error: {e}")

            elif d == "sym_list":
                syms = cfg_full.get('symbols', [])
                text = "🪙 <b>Joriy instrumentlar:</b>\n\n" + "\n".join([f"• <code>{s}</code>" for s in syms])
                ikb = {'keyboard': [
                    [{'text': "➕ Qo'shish"}, {'text': "❌ O'chirish"}],
                    [{'text': "🔙 Asosiy Menyu"}]
                ], 'resize_keyboard': True}
                await self.send(text, cid=uid, kb=json.dumps(ikb))

            elif d == "sym_add" and is_admin:
                self.user_states[uid] = "wait_sym_add"
                ikb = {'keyboard': [[{'text': "🔙 Asosiy Menyu"}]], 'resize_keyboard': True}
                await self.send("➕ <b>Yangi instrument qo'shish:</b>\n\nNomini kiriting (masalan: <code>SOL/USDT</code>):", cid=uid, kb=json.dumps(ikb))

            elif d == "sym_rem" and is_admin:
                syms = cfg_full.get('symbols', [])
                kb_list = [[{'text': f"❌ O'chirish: {s}"}] for s in syms]
                kb_list.append([{'text': "🔙 Asosiy Menyu"}])
                ikb = {'keyboard': kb_list, 'resize_keyboard': True}
                await self.send("❌ <b>O'chirish uchun tanlang:</b>", cid=uid, kb=json.dumps(ikb))

            elif d.startswith("sym_del:") and is_admin:
                target = d.replace("sym_del:", "")
                if target in cfg_full.get('symbols', []):
                    cfg_full['symbols'].remove(target)
                    with open('config/settings.yaml', 'w') as f: yaml.dump(cfg_full, f)
                    await self.send(f"✅ <code>{target}</code> ro'yxatdan o'chirildi.", cid=uid)

            elif d == "tf_menu":
                ikb = {'keyboard': [
                    [{'text': "⏱ Taymfreym: 5m"},  {'text': "⏱ Taymfreym: 15m"}],
                    [{'text': "⏱ Taymfreym: 1h"},  {'text': "⏱ Taymfreym: 4h"}],
                    [{'text': "🔙 Asosiy Menyu"}]
                ], 'resize_keyboard': True}
                await self.send("⏱ <b>Ishchi taymfreymni tanlang:</b>", cid=uid, kb=json.dumps(ikb))

            elif d.startswith("tf_") and d != "tf_menu" and is_admin:
                new_tf = d.replace("tf_", "")
                cfg_full['timeframe'] = new_tf
                with open('config/settings.yaml', 'w') as f: yaml.dump(cfg_full, f)
                await self.send(f"✅ Ishchi taymfreym <b>{new_tf}</b> ga o'zgartirildi.", cid=uid)

            elif d == "risk_menu":
                ikb = {'keyboard': [
                    [{'text': "💰 Risk: 0.5%"}, {'text': "💰 Risk: 1.0%"}],
                    [{'text': "💰 Risk: 2.0%"}, {'text': "💰 Risk: 3.0%"}],
                    [{'text': "💰 Risk: 5.0%"}],
                    [{'text': "🔙 Asosiy Menyu"}]
                ], 'resize_keyboard': True}
                await self.send("💰 <b>Har bir bitim uchun riskni tanlang:</b>", cid=uid, kb=json.dumps(ikb))

            elif d.startswith("risk_") and d != "risk_menu" and is_admin:
                try:
                    new_r = float(d.replace("risk_", ""))
                    if 'trend' not in cfg_full: cfg_full['trend'] = {}
                    cfg_full['trend']['risk_perc'] = new_r
                    with open('config/settings.yaml', 'w') as f: yaml.dump(cfg_full, f)
                    await self.send(f"✅ Har bir bitim uchun risk: <b>{new_r}%</b> ga o'zgartirildi.", cid=uid)
                except: pass

            elif d == "qual_menu":
                curr_q = cfg_full.get('smc', {}).get('min_quality', 75.0)
                ikb = {'keyboard': [
                    [{'text': "🟢 Sifat: 30%"}, {'text': "🟡 Sifat: 50%"}],
                    [{'text': "🟠 Sifat: 75%"}, {'text': "🔴 Sifat: 90%"}],
                    [{'text': "🗑 Statistikani tozalash"}],
                    [{'text': "🔙 Asosiy Menyu"}]
                ], 'resize_keyboard': True}
                await self.send(f"⚙️ <b>Sifat Sozlamasi</b>\n\nJoriy: {curr_q}%", cid=uid, kb=json.dumps(ikb))

            elif d.startswith("setqual_") and is_admin:
                try:
                    new_q = float(d.replace("setqual_", ""))
                    if 'smc' not in cfg_full: cfg_full['smc'] = {}
                    cfg_full['smc']['min_quality'] = new_q
                    with open('config/settings.yaml', 'w') as f: yaml.dump(cfg_full, f)
                    self.db.set_setting("mt5_auto_quality", str(new_q))
                    await self.send(
                        f"✅ Sifat chegarasi <b>{new_q}%</b> ga o'zgartirildi.\n"
                        f"<i>(Avto-Savdo ham endi sifat ≥{new_q}% signallarni ochadi.)</i>",
                        cid=uid
                    )
                except: pass

            elif d == "clear_stats_confirm" and is_admin:
                self.db.clear_all_stats()
                await self.send("✅ Barcha statistika va signallar tarixi muvaffaqiyatli tozalandi!", cid=uid)

            elif d == "set_balance_menu" and is_admin:
                acc = self.mt5.get_account_info()
                if acc.get("connected"):
                    await self.send(
                        f"⚖️ <b>MT5 Real Balans ulangan:</b>\n"
                        f"💰 Balans: <b>${acc['balance']:,.2f}</b>\n"
                        f"📈 Equity: <b>${acc['equity']:,.2f}</b>\n"
                        f"🆓 Free Margin: <b>${acc['free_margin']:,.2f}</b>",
                        cid=uid
                    )
                else:
                    self.user_states[uid] = "wait_balance_set"
                    curr_b = bs.get('terminal', {}).get('balance', 0)
                    await self.send(f"⚖️ <b>Joriy soxta balans: ${curr_b}</b>\n\nYangi soxta balans kiriting (masalan: 5000):", cid=uid)

            elif d == "toggle_ai_review" and is_admin:
                if 'settings' not in bs: bs['settings'] = {}
                cur = bs.get('settings', {}).get('ai_review_enabled', True)
                bs['settings']['ai_review_enabled'] = not cur
                status = "YOQILDI ✅" if bs['settings']['ai_review_enabled'] else "O'CHIRILDI 🔴"
                from utils.persistence import save_state
                save_state(bs)
                await self.send(f"🤖 AI Xulosasi <b>{status}</b>.", cid=uid)

            elif d == "toggle_ai_provider" and is_admin:
                current_provider = self.db.get_setting("ai_provider", "GEMINI")
                new_provider = "CLAUDE" if current_provider == "GEMINI" else "GEMINI"
                self.db.set_setting("ai_provider", new_provider)
                emoji = "🟢" if new_provider == "GEMINI" else "🟣"
                provider_name = "Google Gemini 2.5 Flash" if new_provider == "GEMINI" else "Anthropic Claude 3.5 Sonnet"
                await self.send(
                    f"🧠 <b>AI Provayder o'zgartirildi!</b>\n\n"
                    f"{emoji} Yangi provayder: <b>{new_provider}</b>\n"
                    f"📦 Model: <code>{provider_name}</code>\n\n"
                    f"ℹ️ Keyingi AI tahlildan boshlab kuchga kiradi.",
                    cid=uid
                )

            elif d == "today_signals":
                sigs = self.db.get_today_signals()
                if not sigs:
                    await self.send("📋 <b>Bugungi signallar:</b>\n\n⏳ Hali signal yuborilmagan.", cid=uid)
                else:
                    lines = [f"📋 <b>Bugungi Signallar ({len(sigs)} ta):</b>\n"]
                    for s2 in sigs:
                        icon = signal_reconcile.result_icon(s2['result'])
                        lines.append(
                            f"{icon} <b>{s2['symbol']}</b> {s2['direction']} "
                            f"@ <code>{s2['entry']:.5g}</code> "
                            f"[{s2['quality']}%] {s2['time'][11:16]}"
                        )
                    await self.send("\n".join(lines), cid=uid)

            elif d == "monthly_pnl":
                d7  = self.db.get_period_pnl(days=7)
                d30 = self.db.get_period_pnl(days=30)
                msg = (
                    f"📈 <b>P&L Hisoboti (R-hisobida):</b>\n\n"
                    f"📅 <b>So'nggi 7 kun:</b>\n"
                    f"   ✅ TP: {d7['tp']} | ❌ SL: {d7['sl']} | ⏭ Skip: {d7['skip']}\n"
                    f"   🏆 Win-Rate: <b>{d7['winrate']}%</b> | Jami: {d7['total_r']:+.1f}R\n\n"
                    f"📅 <b>So'nggi 30 kun:</b>\n"
                    f"   ✅ TP: {d30['tp']} | ❌ SL: {d30['sl']} | ⏭ Skip: {d30['skip']}\n"
                    f"   🏆 Win-Rate: <b>{d30['winrate']}%</b> | Jami: {d30['total_r']:+.1f}R\n\n"
                    f"<i>⏳ Faqat TP/SL belgilangan signallar hisoblanadi.</i>"
                )
                await self.send(msg, cid=uid)

            elif d == "signal_history":
                sigs = self.db.get_today_signals()
                if not sigs:
                    conn = self.db._get_conn()
                    try:
                        rows = conn.execute(
                            "SELECT time, symbol, direction, entry, quality, result "
                            "FROM signals ORDER BY id DESC LIMIT 10"
                        ).fetchall()
                    finally:
                        conn.close()
                    if not rows:
                        await self.send("📜 <b>Signallar tarixi:</b>\n\n⏳ Hali signal yo'q.", cid=uid)
                    else:
                        lines = ["📜 <b>Oxirgi signallar:</b>\n"]
                        for r in rows:
                            icon = {"WIN":"✅","LOSS":"❌","SKIP":"⏭","PENDING":"⏳"}.get(r[5],"•")
                            lines.append(f"{icon} <b>{r[1]}</b> {r[2]} @ <code>{r[3]:.5g}</code> [{r[4]}%] {r[0][5:16]}")
                        await self.send("\n".join(lines), cid=uid)
                else:
                    lines = ["📜 <b>Bugungi Signallar:</b>\n"]
                    for s2 in sigs[:10]:
                        icon = {"WIN":"✅","LOSS":"❌","SKIP":"⏭","PENDING":"⏳"}.get(s2['result'],"•")
                        lines.append(f"{icon} <b>{s2['symbol']}</b> {s2['direction']} @ <code>{s2['entry']:.5g}</code> [{s2['quality']}%] {s2['time'][11:16]}")
                    await self.send("\n".join(lines), cid=uid)

            elif d == "alert_list":
                alerts = self.price_alerts.get(uid, [])
                if not alerts:
                    msg = "🔔 <b>Alert ro'yxati:</b>\n\n⏳ Hozircha alert o'rnatilmagan."
                else:
                    lines = ["🔔 <b>Aktiv Alertlar:</b>\n"]
                    for i, (sym, price, direction) in enumerate(alerts):
                        lines.append(f"{i+1}. <b>{sym}</b> {direction} <code>{price}</code>")
                    msg = "\n".join(lines)
                ikb = {'keyboard': [
                    [{'text': "➕ Yangi Alert"}, {'text': "🗑 Hammasini O'chir"}],
                    [{'text': "🔙 Asosiy Menyu"}]
                ], 'resize_keyboard': True}
                await self.send(msg, cid=uid, kb=json.dumps(ikb))

            elif d == "alert_add":
                self.user_states[uid] = "wait_alert_sym"
                await self.send(
                    "🔔 <b>Yangi Price Alert:</b>\n\n"
                    "1-qadam: Instrument nomini kiriting\n"
                    "Masalan: <code>XAU/USD</code> yoki <code>BTC/USDT</code>", cid=uid)

            elif d == "alert_clear":
                self.price_alerts.pop(uid, None)
                await self.send("✅ Barcha alertlar o'chirildi.", cid=uid)

            elif d == "tz_menu":
                ikb = {'keyboard': [
                    [{'text': "🇺🇿 UTC+5 (UZT)"}, {'text': "🇹🇷 UTC+3 (MSK)"}],
                    [{'text': "🇦🇪 UTC+2 (EET)"}, {'text': "🇦🇪 UTC+0 (GMT)"}],
                    [{'text': "🇦🇪 UTC+8 (SGT)"}],
                    [{'text': "🔙 Asosiy Menyu"}]
                ], 'resize_keyboard': True}
                curr_tz = bs.get('settings', {}).get('tz_offset', 5)
                await self.send(f"🌍 <b>Vaqt Zonasi (joriy: UTC+{curr_tz}):</b>", cid=uid, kb=json.dumps(ikb))

            elif d.startswith("tz_set:"):
                tz_offset = int(d.replace("tz_set:", ""))
                if 'settings' not in bs: bs['settings'] = {}
                bs['settings']['tz_offset'] = tz_offset
                from utils.persistence import save_state
                save_state(bs)
                await self.send(f"✅ Vaqt zonasi <b>UTC+{tz_offset}</b> ga o'zgartirildi.", cid=uid)

            elif d == "stat_winrate":
                st = self.db.get_stats(limit=100)
                ikb = {'keyboard': [[{'text': "🗑 Statistikani tozalash"}], [{'text': "🔙 Asosiy Menyu"}]], 'resize_keyboard': True}
                if st['total'] == 0:
                    msg = (f"📊 <b>Statistika (Faqat Signallar):</b>\n\n"
                           f"📈 Jami yuborilgan signallar: <b>{st.get('total_signals', 0)} ta</b>\n"
                           f"⏳ Natija kutilayotgan: <b>{st.get('pending', 0)} ta</b>\n"
                           f"<i>Signal TP1/SL ga yetganda yoki MT5 dagi bitim yopilganda natija yoziladi.</i>")
                else:
                    msg = (f"📊 <b>Signal Statistikasi (Oxirgi {st['total']} ta):</b>\n\n"
                           f"✅ Foyda (TP): {st['tp']}\n"
                           f"❌ Zarar (SL): {st['sl']}\n"
                           f"📈 Jami signallar: {st.get('total_signals', 0)} "
                           f"(⏳ kutilayotgan: {st.get('pending', 0)})\n\n"
                           f"🏆 <b>Win-Rate: {st['winrate']}%</b>\n"
                           f"💰 Jami foyda: {st['profit']} R")
                await self.send(msg, cid=uid, kb=json.dumps(ikb))

            if cb.get('data', '').startswith('doc_yes_') or cb.get('data', '').startswith('doc_no_'):
                parts = cb['data'].split('_', 2)
                action = parts[1]
                consent_key = parts[2] if len(parts) > 2 else ''
                pending = getattr(self, '_pending_docs', {})
                doc_info = pending.pop(consent_key, None)

                try: await sess.post(f"{self.base}/answerCallbackQuery", proxy=self.proxy, json={'callback_query_id': cb['id']})
                except: pass

                if action == 'no' or not doc_info:
                    await self.send("\u274c Fayl tahlili bekor qilindi.", cid=uid)
                    return off

                fid2 = doc_info['fid']
                fname2 = doc_info['fname']
                await self.send(f"\U0001f6e1\ufe0f <b>{fname2}</b> xavfsizlik tekshiruvidan o'tkazilmoqda...", cid=uid)
                try:
                    import hashlib
                    async with sess.get(f"{self.base}/getFile?file_id={fid2}", proxy=self.proxy) as gr2:
                        if gr2.status != 200:
                            await self.send("\u274c Fayl yuklab bo'lmadi.", cid=uid); return off
                        fpath2 = (await gr2.json())['result']['file_path']
                        async with sess.get(f"https://api.telegram.org/file/bot{self.cfg['bot_token']}/{fpath2}", proxy=self.proxy) as dr2:
                            if dr2.status != 200:
                                await self.send("\u274c Fayl yuklab bo'lmadi.", cid=uid); return off
                            file_bytes2 = await dr2.read()

                    sha256 = hashlib.sha256(file_bytes2).hexdigest()
                    vt_key = self.cfg.get('virustotal_api_key', '') or os.environ.get('VIRUSTOTAL_API_KEY', '')
                    is_safe = True
                    if vt_key:
                        vt_url = f"https://www.virustotal.com/api/v3/files/{sha256}"
                        async with sess.get(vt_url, headers={'x-apikey': vt_key}, proxy=self.proxy) as vt_r:
                            if vt_r.status == 200:
                                vt_data = await vt_r.json()
                                malicious = vt_data.get('data', {}).get('attributes', {}).get('last_analysis_stats', {}).get('malicious', 0)
                                if malicious > 0:
                                    is_safe = False
                                    await self.send(
                                        f"\U0001f6a8 <b>VIRUS TOPILDI!</b>\n"
                                        f"Fayl: <b>{fname2}</b>\n"
                                        f"Xavfli topilgan: <b>{malicious}</b> ta antivirus\n\n"
                                        f"Fayl RAD ETILDI va o'chirildi.",
                                        cid=uid
                                    )
                    else:
                        await self.send("\u26a0\ufe0f VirusTotal kaliti yo'q. Faylni ehtiyotkorlik bilan tahlil qilamiz.", cid=uid)

                    if is_safe:
                        await self.send("\u2705 Fayl xavfsiz topildi! Tahlil boshlanmoqda...", cid=uid)
                        extracted_text = ""
                        try:
                            if fname2.endswith('.pdf'):
                                from PyPDF2 import PdfReader
                                reader = PdfReader(io.BytesIO(file_bytes2))
                                extracted_text = "\n".join([page.extract_text() for page in reader.pages if page.extract_text()])
                            elif fname2.endswith('.docx'):
                                from docx import Document
                                doc_obj = Document(io.BytesIO(file_bytes2))
                                extracted_text = "\n".join([p.text for p in doc_obj.paragraphs])
                            elif fname2.endswith('.csv'):
                                import pandas as pd
                                df_csv = pd.read_csv(io.BytesIO(file_bytes2))
                                extracted_text = df_csv.head(50).to_string()
                            elif fname2.endswith('.json'):
                                raw_j = json.loads(file_bytes2)
                                if isinstance(raw_j, dict) and 'messages' in raw_j:
                                    msgs_j = []
                                    for mj in raw_j.get('messages', [])[-80:]:
                                        t_val = mj.get('text', '')
                                        if isinstance(t_val, list):
                                            t_val = "".join([x.get('text', '') if isinstance(x, dict) else str(x) for x in t_val])
                                        if str(t_val).strip():
                                            msgs_j.append(f"[{mj.get('date', '')[:16]}] {str(t_val).strip()[:400]}")
                                    extracted_text = "\n".join(msgs_j)[:10000]
                                else:
                                    extracted_text = json.dumps(raw_j, indent=2, ensure_ascii=False)[:4000]
                            elif fname2.endswith(('.xlsx', '.xls')):
                                import pandas as pd
                                df_xl = pd.read_excel(io.BytesIO(file_bytes2))
                                extracted_text = df_xl.head(50).to_string()
                            
                            if extracted_text and len(extracted_text.strip()) > 5:
                                final_text = f"Fayl mazmuni ({fname2}):\n\n{extracted_text.strip()[:3000]}"
                                with self.lock: bs['ai_requests'].append({
                                    'type': 'mentor_qa',
                                    'symbol': 'SMC',
                                    'chat_id': uid,
                                    'text': final_text,
                                    'image': None
                                })
                            else:
                                await self.send("\u26a0\ufe0f Fayldan matn ajratib bo'lmadi. Ehtimol bu skanerlangan PDF (rasm) yoki bo'sh fayl.", cid=uid)
                        except Exception as e:
                            logger.error(f"Fayl o'qishda xato: {e}")
                            await self.send(f"\u274c Faylni o'qishda xatolik yuz berdi: {e}", cid=uid)
                except Exception as e:
                    logger.error(f"VirusTotal callback xato: {e}")
                    await self.send(f"\u274c Tekshirishda xatolik: {e}", cid=uid)
                return off

            try: await sess.post(f"{self.base}/answerCallbackQuery", proxy=self.proxy, json={'callback_query_id': cb['id']})
            except: pass
            return off

        # ── MESSAGES ─────────────────────────────────────────────────────────
        elif m:
            t = m.get('text', '')

            if not t and not m.get('photo') and not m.get('document'): return off

            if t == "/start":
                self.user_states.pop(uid, None)
                self.user_modules.pop(uid, None)
                current_state = None
                
                if uid not in self.onboarding_done:
                    self.onboarding_done.add(uid)
                    onboard = (
                        "🚀 <b>GEMINI SMC TITAN V27.2 ga xush kelibsiz!</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━\n"
                        "📖 <b>Qanday foydalanish kerak:</b>\n\n"
                        "➕ <b>1-qadam:</b> \"📊 Texnik Tahlil\" → instrument tanlang\n"
                        "➕ <b>2-qadam:</b> Signal avtomatik keladi (sifat ≥75%)\n"
                        "➕ <b>3-qadam:</b> Signal natijasida ✅ TP yoki ❌ SL bosing\n"
                        "➕ <b>4-qadam:</b> ❤️ Bot har soat ishlayotganini tasdiqlaydi\n\n"
                        "ℹ️ <b>Yordam:</b> \"📖 Qo'llanma\" tugmasini bosing"
                    )
                    await self.send(onboard, cid=uid)

                if is_admin:
                    with self.lock: bs['panic_request'] = False

                await self.send("<b>V27.2 A+ TITAN MASTER</b> botiga xush kelibsiz! 🚀", cid=uid, kb=KB)
                return off

            if t.startswith("/sahifa") or t.startswith("/page"):
                import re as _re
                match = _re.match(r"^/(?:sahifa|page)\s+(\d+)(?:\s+(.+))?$", t.strip(), _re.IGNORECASE)
                if not match:
                    await self.send("⚠️ <b>Format xato.</b>\nFoydalanish: <code>/sahifa &lt;sahifa_raqami&gt; [kitob_nomi]</code>\nMasalan: <code>/sahifa 15 smc</code>", cid=uid)
                    return off
                
                page_num = int(match.group(1))
                book_keyword = match.group(2).lower().strip() if match.group(2) else ""
                k_base = "bilim_bazasi"
                if not os.path.exists(k_base):
                    await self.send("❌ Xatolik: Bilimlar bazasi papkasi topilmadi.", cid=uid)
                    return off
                
                pdfs = [f for f in os.listdir(k_base) if f.lower().endswith(".pdf")]
                if not pdfs:
                    await self.send("❌ Xatolik: Bilimlar bazasida birorta ham PDF kitob topilmadi.", cid=uid)
                    return off
                
                matched_pdf = None
                if book_keyword:
                    for pdf in pdfs:
                        if book_keyword in pdf.lower():
                            matched_pdf = pdf
                            break
                if not matched_pdf:
                    for pdf in pdfs:
                        if "smc" in pdf.lower() or "darsliklar" in pdf.lower():
                            matched_pdf = pdf
                            break
                if not matched_pdf:
                    matched_pdf = pdfs[0]
                
                pdf_path = os.path.join(k_base, matched_pdf)
                try:
                    import fitz
                    doc = fitz.open(pdf_path)
                    zero_idx = page_num - 1
                    if zero_idx < 0 or zero_idx >= len(doc):
                        await self.send(f"❌ Xatolik: Kitobda bunday sahifa yo'q!\nJami sahifalar soni: <b>{len(doc)}</b> ta.", cid=uid)
                        doc.close()
                        return off
                    await self.send(f"⏳ <b>{matched_pdf}</b> kitobidan <b>{page_num}-sahifa</b> rasmga aylantirilmoqda...", cid=uid)
                    page = doc.load_page(zero_idx)
                    pix = page.get_pixmap(dpi=150)
                    img_bytes = pix.tobytes("png")
                    doc.close()
                    await self.send_photo(photo=img_bytes, caption=f"📖 <b>{matched_pdf}</b>\n📄 <b>Sahifa: {page_num}</b>", cid=uid)
                except Exception as e:
                    logger.error(f"PDF page rendering error: {e}")
                    await self.send(f"❌ Xatolik: Sahifani rasmga o'tkazib bo'lmadi.\n{e}", cid=uid)
                return off
            
            MENU_BUTTONS = [
                "📊 Texnik Tahlil", "🌐 Fundamental", "👨‍🏫 Jonli SMC Trener", 
                "💬 AI Chat Assistant", "⚡ Scalping AI", "📈 Hisobot", 
                "⚙️ Sozlamalar", "⚖️ Risk Status", "📖 Qo'llanma", 
                "🧪 Test Signal", "🚨 PANIC CLOSE ALL", "🤖 Robotlar", "➕ Robot Yuklash", "🔌 Hisobga Ulanish", "📊 Ochiq Bitimlar", "📋 Umumiy Holat"
            ]
            if any(btn in t for btn in MENU_BUTTONS):
                self.user_states.pop(uid, None)
                current_state = None

            # ── MT5 FSM (Login -> Parol -> Server, Kunlik Limit, Spread Limit) ──
            if t in ("/cancel", "bekor") and current_state in {
                "wait_mt5_login", "wait_mt5_password", "wait_mt5_server",
                "wait_mt5_dd", "wait_mt5_spread", "wait_mt5_dtpsl", "wait_sub_cfg", "wait_sub_plan_add", "wait_sub_plan_edit",
                "wait_whitelist_uid", "wait_block_uid", "wait_admin_link", "wait_extra_text", "wait_tg_api_id", "wait_tg_api_hash", "wait_tg_phone", "wait_tg_code", "wait_tg_2fa", "wait_tg_ch_ref", "wait_tg_ch_query"
            }:
                self.user_states.pop(uid, None)
                self.temp_data.pop(uid, None)
                await self.send("🚫 Bekor qilindi.", cid=uid)
                return off

            if current_state == "wait_sub_receipt":
                if t and t.strip().lower() in ("/cancel", "bekor"):
                    self.user_states.pop(uid, None)
                    self.temp_data.pop(uid, None)
                    await self._send_subscription_menu(uid)
                    return off
                photo_fid = m['photo'][-1]['file_id'] if m.get('photo') else None
                if not photo_fid and m.get('document'):
                    mime = (m['document'].get('mime_type') or '').lower()
                    if mime.startswith('image/'):
                        photo_fid = m['document']['file_id']
                if not photo_fid:
                    await self.send(
                        "⚠️ Iltimos, to'lov chekining <b>rasmini (skrinshot)</b> yuboring.\n"
                        "<i>(Bekor qilish uchun /cancel yozing)</i>",
                        cid=uid, kb=json.dumps({'inline_keyboard': [self._sub_contact_row()]})
                    )
                    return off
                code = self.temp_data.get(uid, {}).get("sub_plan_code", "1m")
                plans_map = self._get_sub_plans(); pl = plans_map.get(code) or next(iter(plans_map.values()), {"name": "1 Oy", "days": 30, "price": "150 000 so'm"})
                u_from = m.get('from', {})
                uname = u_from.get('username', '')
                fname = u_from.get('first_name', '') or "Mijoz"
                pay_id = self.db.create_sub_payment(
                    uid, uname, fname, code, pl["name"], pl["days"], pl["price"], photo_fid
                )
                self.user_states.pop(uid, None)
                self.temp_data.pop(uid, None)
                await self.send(
                    f"⏳ <b>Chekingiz (#{pay_id}) adminga yuborildi!</b>\n"
                    f"Tarif: <b>{pl['name']}</b> ({pl['price']})\n\n"
                    f"Tasdiqlanishini kuting. Agar javob kelmasa, quyidagi tugmalar orqali adminga murojaat qiling:",
                    cid=uid, kb=json.dumps({'inline_keyboard': [self._sub_contact_row()]})
                )
                adm_caption = (
                    f"💳 <b>YANGI OBUNA TO'LOVI #{pay_id}</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 Mijoz: <b>{fname}</b>" + (f" (@{uname})" if uname else "") + "\n"
                    f"🆔 ID: <code>{uid}</code>\n"
                    f"📦 Tarif: <b>{pl['name']}</b> ({pl['price']})"
                )
                adm_kb = json.dumps({'inline_keyboard': [[
                    {'text': "✅ Tasdiqlash", 'callback_data': f"sub_ok:{pay_id}"},
                    {'text': "❌ Rad etish", 'callback_data': f"sub_no:{pay_id}"},
                ]]})
                for adm_id in self.admins:
                    await self._send_photo_by_id(adm_id, photo_fid, adm_caption, kb=adm_kb)
                return off

            if current_state == "wait_robot_file" and is_admin:
                if t in ("/cancel", "bekor"):
                    self.user_states.pop(uid, None)
                    await self.send("🚫 Robot yuklash bekor qilindi.", cid=uid)
                    return off
                doc = m.get('document')
                if not doc:
                    await self.send("⚠️ Iltimos, <code>.py</code>, <code>.ex5</code> yoki <code>.mq5</code> fayl yuboring (bekor qilish: /cancel).", cid=uid)
                    return off
                fname = doc.get('file_name', '')
                lower_name = fname.lower()
                if not (lower_name.endswith('.py') or lower_name.endswith('.ex5') or lower_name.endswith('.mq5')):
                    await self.send("❌ Faqat <code>.py</code>, <code>.ex5</code> yoki <code>.mq5</code> fayl qabul qilinadi.", cid=uid)
                    return off
                fid = doc['file_id']
                async with sess.get(f"{self.base}/getFile?file_id={fid}", proxy=self.proxy) as gr:
                    if gr.status != 200:
                        await self.send("❌ Faylni yuklab bo'lmadi.", cid=uid)
                        return off
                    fpath = (await gr.json())['result']['file_path']
                    token_use = self.token or self.cfg.get('bot_token', '')
                    async with sess.get(f"https://api.telegram.org/file/bot{token_use}/{fpath}", proxy=self.proxy) as dr:
                        if dr.status != 200:
                            await self.send("❌ Faylni yuklab bo'lmadi.", cid=uid)
                            return off
                        fbytes = await dr.read()
                self.user_states.pop(uid, None)
                if lower_name.endswith('.py'):
                    ok, msg = self.robots.save_python_robot(fbytes, fname)
                else:
                    ok, msg = self.robots.save_mt5_ea(fbytes, fname)
                await self.send(msg, cid=uid)
                await self._send_robots_menu(uid)
                return off

            if current_state == "wait_mt5_login" and is_admin and t:
                if not t.strip().isdigit():
                    await self.send("❌ Login faqat raqamlardan iborat bo'lishi kerak (masalan: <code>12345678</code>):", cid=uid)
                    return off
                self.temp_data[uid] = {"mt5_login": int(t.strip())}
                self.user_states[uid] = "wait_mt5_password"
                await self.send("2/3-qadam: <b>MT5 Parolingizni</b> kiriting:", cid=uid)
                return off

            if current_state == "wait_mt5_password" and is_admin and t:
                self.temp_data.setdefault(uid, {})["mt5_password"] = t.strip()
                self.user_states[uid] = "wait_mt5_server"
                await self.send("3/3-qadam: <b>MT5 Server nomini</b> kiriting (masalan: <code>XMGlobal-MT5 9</code>):", cid=uid)
                return off

            if current_state == "wait_mt5_server" and is_admin and t:
                self.temp_data.setdefault(uid, {})["mt5_server"] = t.strip()
                self.user_states[uid] = "wait_mt5_path"
                await self.send(
                    "4/4-qadam (ixtiyoriy): Agar parallel savdo uchun alohida MT5 terminali bo'lsa, "
                    "<code>terminal64.exe</code> yo'lini kiriting.\n"
                    "<i>Oddiy ulanish uchun <code>/skip</code> yozing:</i>",
                    cid=uid
                )
                return off

            if current_state == "wait_mt5_path" and is_admin and t:
                creds = self.temp_data.pop(uid, {})
                self.user_states.pop(uid, None)
                login = creds.get("mt5_login")
                password = creds.get("mt5_password", "")
                server = creds.get("mt5_server", "")
                t_path = "" if t.strip().lower() in ("/skip", "skip", "-") else t.strip()
                await self.send(f"⏳ <code>{login}</code> ({server}) ga ulanilmoqda...", cid=uid)
                ok, msg = self.mt5.connect(login, password, server, save=True, terminal_path=t_path)
                await self.send(f"{'✅' if ok else '❌'} {msg}", cid=uid)
                await self._send_mt5_menu(uid)
                return off

            if current_state == "wait_mt5_acc_path" and is_admin and t:
                meta = self.temp_data.pop(uid, {})
                self.user_states.pop(uid, None)
                acc_id = int(meta.get("edit_acc_id", 0))
                t_path = "" if t.strip().lower() in ("/skip", "skip", "-") else t.strip()
                ok, msg = self.mt5.set_terminal_path(acc_id, t_path)
                await self.send(msg, cid=uid)
                await self._send_account_dashboard(uid, acc_id)
                return off

            if current_state == "wait_mt5_dd" and is_admin and t:
                try:
                    val = float(t.strip().replace("%", "").replace(",", "."))
                    if val <= 0 or val > 50:
                        raise ValueError
                    self.db.set_setting("mt5_daily_dd_pct", str(val))
                    self.user_states.pop(uid, None)
                    await self.send(f"✅ Kunlik zarar limiti <b>-{val}%</b> qilib belgilandi.", cid=uid)
                    await self._send_mt5_menu(uid)
                except ValueError:
                    await self.send("❌ 0.5 dan 50 gacha son kiriting (masalan: <code>3.0</code>):", cid=uid)
                return off

            if current_state == "wait_mt5_spread" and is_admin and t:
                try:
                    val = float(t.strip().replace(",", "."))
                    if val <= 0 or val > 100:
                        raise ValueError
                    self.db.set_setting("mt5_max_spread_pips", str(val))
                    self.user_states.pop(uid, None)
                    await self.send(f"✅ Maksimal ruxsat etilgan spread <b>{val} pip</b> qilib belgilandi.", cid=uid)
                    await self._send_mt5_menu(uid)
                except ValueError:
                    await self.send("❌ Musbat son kiriting (masalan: <code>3.5</code>):", cid=uid)
                return off

            if current_state == "wait_mt5_dtpsl" and is_admin and t:
                try:
                    parts = t.strip().replace(",", ".").split()
                    if len(parts) == 1:
                        tp_v, sl_v = float(parts[0]), 0.0
                    elif len(parts) >= 2:
                        tp_v, sl_v = float(parts[0]), float(parts[1])
                    else:
                        raise ValueError
                    if tp_v < 0 or sl_v < 0 or tp_v > 10000 or sl_v > 10000:
                        raise ValueError
                    self.db.set_setting("mt5_dollar_tp", str(tp_v))
                    self.db.set_setting("mt5_dollar_sl", str(sl_v))
                    self.user_states.pop(uid, None)
                    if tp_v == 0 and sl_v == 0:
                        await self.send("🔴 Dollar bo'yicha TP/SL o'chirildi (SMC TP/SL ishlaydi).", cid=uid)
                    else:
                        await self.send(f"✅ Dollar bo'yicha saqlandi: <b>TP ${tp_v:g} | SL ${sl_v:g}</b>", cid=uid)
                    await self._send_mt5_menu(uid)
                except ValueError:
                    await self.send("❌ Noto'g'ri format. Masalan: <code>2 1</code> (TP $2, SL $1) yoki <code>0 0</code>:", cid=uid)
                return off

            if current_state == "wait_sub_plan_add" and is_admin and t:
                parts = [x.strip() for x in t.split("|")]
                if len(parts) < 3 or not parts[1].isdigit():
                    await self.send("❌ Format: <code>Nomi | Kunlar | Narxi</code>\nMasalan: <code>6 Oy | 180 | 700 000 so'm</code>", cid=uid)
                    return off
                p_name, p_days, p_price = parts[0], int(parts[1]), parts[2]
                plans_list = self._load_sub_plans_list()
                new_code = f"p_{int(time.time())}"
                plans_list.append({"code": new_code, "name": p_name, "days": p_days, "price": p_price})
                self._save_sub_plans_list(plans_list)
                self.user_states.pop(uid, None)
                await self.send(f"✅ Yangi tarif qo'shildi: <b>{p_name}</b> ({p_days} kun — {p_price})", cid=uid)
                await self._send_sub_admin_settings(uid)
                return off

            if current_state == "wait_sub_plan_edit" and is_admin and t:
                code = self.temp_data.get(uid, {}).get("edit_plan_code")
                plans_list = self._load_sub_plans_list()
                target = next((pl for pl in plans_list if pl.get("code") == code), None)
                if not target:
                    self.user_states.pop(uid, None)
                    await self.send("❌ Tarif topilmadi.", cid=uid)
                    return off
                parts = [x.strip() for x in t.split("|")]
                if len(parts) == 1:
                    target["price"] = parts[0]
                elif len(parts) >= 3 and parts[1].isdigit():
                    target["name"] = parts[0]
                    target["days"] = int(parts[1])
                    target["price"] = parts[2]
                else:
                    await self.send("❌ Format: <code>Nomi | Kunlar | Narxi</code> yoki faqat yangi narxni yozing.", cid=uid)
                    return off
                self._save_sub_plans_list(plans_list)
                self.user_states.pop(uid, None)
                self.temp_data.pop(uid, None)
                await self.send(f"✅ Tarif yangilandi: <b>{target['name']}</b> — {target['price']}", cid=uid)
                await self._send_sub_admin_settings(uid)
                return off

            if current_state == "wait_sub_cfg" and is_admin and t:
                cfg_key = self.temp_data.get(uid, {}).get("sub_cfg_key")
                if cfg_key:
                    self.db.set_setting(cfg_key, t.strip())
                    self.user_states.pop(uid, None)
                    self.temp_data.pop(uid, None)
                    await self.send(f"✅ Saqlandi: <b>{t.strip()}</b>", cid=uid)
                    await self._send_sub_admin_settings(uid)
                return off

            if current_state == "wait_whitelist_uid" and is_admin and t:
                if t.strip().isdigit():
                    target_uid = t.strip()
                    existing = self.db.get_user_status(target_uid)
                    if existing is None:
                        self.db.register_or_update_user(target_uid, default_status="ACTIVE")
                    else:
                        self.db.update_user_status(target_uid, "ACTIVE")
                    self.user_states.pop(uid, None)
                    await self.send(f"✅ <b>Foydalanuvchi ruxsatga olindi!</b>\nID: <code>{target_uid}</code> → ACTIVE", cid=uid)
                else:
                    await self.send("❌ Faqat raqamli ID kiriting (masalan: <code>123456789</code>).", cid=uid)
                return off

            if current_state == "wait_block_uid" and is_admin and t:
                if t.strip().isdigit():
                    target_uid = t.strip()
                    existing = self.db.get_user_status(target_uid)
                    if existing is None:
                        self.db.register_or_update_user(target_uid, default_status="BLOCKED")
                    else:
                        self.db.update_user_status(target_uid, "BLOCKED")
                    self.user_states.pop(uid, None)
                    await self.send(f"⛔ <b>Foydalanuvchi bloklandi!</b>\nID: <code>{target_uid}</code> → BLOCKED", cid=uid)
                else:
                    await self.send("❌ Faqat raqamli ID kiriting (masalan: <code>123456789</code>).", cid=uid)
                return off

            if current_state == "wait_admin_link" and is_admin and t:
                new_link = t.strip()
                self.db.set_setting("admin_link", new_link)
                self.user_states.pop(uid, None)
                await self.send(f"✅ <b>Admin havola yangilandi!</b>\nYangi havola: <b>{new_link}</b>", cid=uid)
                return off

            if current_state == "wait_extra_text" and is_admin and t:
                if t.strip().lower() in ("/clear", "clear"):
                    self.db.set_setting("blocked_message_extra", "")
                    await self.send("🗑 Qo'shimcha matn o'chirildi.", cid=uid)
                else:
                    self.db.set_setting("blocked_message_extra", t.strip())
                    await self.send(f"✅ <b>Qo'shimcha matn saqlandi!</b>\nMatn: <i>{t.strip()}</i>", cid=uid)
                self.user_states.pop(uid, None)
                return off

            if current_state == "wait_alert_sym" and t:
                self.temp_data[uid] = {'alert_sym': t.upper().strip()}
                self.user_states[uid] = "wait_alert_price"
                await self.send(
                    f"🔔 Instrument: <b>{t.upper().strip()}</b>\n\n"
                    "2-qadam: Narxni kiriting\nMasalan: <code>2400.50</code>", cid=uid)
                return off

            if current_state == "wait_alert_price" and t:
                try:
                    target_price = float(t.strip().replace(',', '.'))
                    sym = self.temp_data.get(uid, {}).get('alert_sym', '?')
                    if uid not in self.price_alerts: self.price_alerts[uid] = []
                    if len(self.price_alerts[uid]) >= 10:
                        self.price_alerts[uid].pop(0)
                    self.price_alerts[uid].append((sym, target_price, '↔️ any'))
                    self.user_states.pop(uid, None)
                    self.temp_data.pop(uid, None)
                    await self.send(
                        f"✅ <b>Alert o'rnatildi:</b>\nInstrument: <b>{sym}</b>\nNarx: <code>{target_price}</code>\n\n"
                        f"<i>Narx bu darajaga yetganda xabar olasiz.</i>", cid=uid)
                except ValueError:
                    await self.send("❌ Xato format. Faqat raqam kiriting (masalan: <code>2400.50</code>).", cid=uid)
                return off

            if current_state == "wait_sym_add" and is_admin:
                sym_name = t.upper().strip()
                if "/" in sym_name and len(sym_name) < 15:
                    if sym_name not in cfg_full.get('symbols', []):
                        cfg_full['symbols'].append(sym_name)
                        with open('config/settings.yaml', 'w') as f: yaml.dump(cfg_full, f)
                        await self.send(f"✅ <code>{sym_name}</code> instrumentlar ro'yxatiga qo'shildi.", cid=uid)
                    else:
                        await self.send(f"⚠️ <code>{sym_name}</code> allaqachon mavjud.", cid=uid)
                else:
                    await self.send("❌ Xato format. Masalan: <code>SOL/USDT</code>", cid=uid)
                self.user_states.pop(uid, None)
                return off

            if current_state == "wait_balance_set" and is_admin:
                try:
                    new_bal = float(t.strip())
                    if new_bal < 0: raise ValueError
                    with self.lock:
                        if 'terminal' not in bs: bs['terminal'] = {}
                        bs['terminal']['balance'] = new_bal
                    from utils.persistence import save_state
                    save_state(bs)
                    await self.send(f"✅ <b>Yangi soxta balans o'rnatildi: ${new_bal}</b>", cid=uid)
                except ValueError:
                    await self.send("❌ Xato! Faqat musbat raqam kiriting (masalan: 5000).", cid=uid)
                self.user_states.pop(uid, None)
                return off

            if current_state == "in_session":
                if t and t.lower() in ["chiqish", "exit", "stop", "/stop"]:
                    self.user_states.pop(uid, None)
                    self.user_modules.pop(uid, None)
                    await self.send("🚪 Trener rejimidan chiqdingiz.", cid=uid, kb=KB)
                    return off

                img_data = None
                if m.get('photo'):
                    fid = m['photo'][-1]['file_id']
                    async with sess.get(f"{self.base}/getFile?file_id={fid}", proxy=self.proxy) as gr:
                        if gr.status == 200:
                            fpath = (await gr.json())['result']['file_path']
                            async with sess.get(f"https://api.telegram.org/file/bot{self.cfg['bot_token']}/{fpath}", proxy=self.proxy) as dr:
                                img_data = await dr.read() if dr.status == 200 else None

                doc = m.get('document')
                if doc and current_state == "in_session":
                    fname = doc.get('file_name', '').lower()
                    fid = doc['file_id']
                    valid_exts = ['.pdf', '.docx', '.csv', '.json', '.xlsx', '.xls']
                    if any(fname.endswith(ext) for ext in valid_exts):
                        MAX_FILE_SIZE = 20 * 1024 * 1024
                        fsize = doc.get('file_size', 0)
                        if fsize > MAX_FILE_SIZE:
                            await self.send(
                                f"⛔ <b>Fayl juda katta!</b> ({fsize // (1024*1024)} MB)\n📌 Maksimal hajm: <b>20 MB</b>",
                                cid=uid
                            )
                            return off

                        import uuid as _uuid
                        consent_key = _uuid.uuid4().hex[:12]
                        if not hasattr(self, '_pending_docs'):
                            self._pending_docs = {}
                        self._pending_docs[consent_key] = {'fid': fid, 'fname': fname, 'uid': uid}

                        kb_inline = json.dumps({'inline_keyboard': [[
                            {'text': "✅ Ha, tekshirib o'qi", 'callback_data': f'doc_yes_{consent_key}'},
                            {'text': "❌ Yo'q, bekor qil", 'callback_data': f'doc_no_{consent_key}'}
                        ]]})
                        await self.send(
                            f"⚠️ <b>Diqqat!</b>\n\n<b>{fname}</b> fayli xavfsizlik maqsadida VirusTotal tizimida tekshiriladi.\nBunga rozimisiz?",
                            cid=uid, kb=kb_inline
                        )
                        return off
                    else:
                        await self.send("⚠️ Faqat .pdf, .docx, .csv, .json va .xlsx fayllar qabul qilinadi.", cid=uid)
                        return off

                user_text = t or m.get('caption', '') or "Ushbu rasmni tahlil qiling."
                module_type = self.user_modules.get(uid, 'mentor_qa')
                detected_symbol = 'SMC'
                search_text = user_text
                reply_to = m.get('reply_to_message', {})
                if reply_to:
                    search_text += " " + (reply_to.get('text', '') or reply_to.get('caption', '') or "")
                if search_text:
                    _SYMBOL_HINTS = {
                        'gold': 'XAU/USD', 'xau/usd': 'XAU/USD', 'xau': 'XAU/USD', 'oltin': 'XAU/USD', 'xausd': 'XAU/USD',
                        'silver': 'XAG/USD', 'xag/usd': 'XAG/USD', 'xag': 'XAG/USD', 'kumush': 'XAG/USD',
                        'btc': 'BTC/USDT', 'btc/usdt': 'BTC/USDT', 'bitcoin': 'BTC/USDT',
                        'eth': 'ETH/USDT', 'eth/usdt': 'ETH/USDT', 'ethereum': 'ETH/USDT', 'efir': 'ETH/USDT',
                        'eur': 'EUR/USD', 'eur/usd': 'EUR/USD', 'gbp': 'GBP/USD', 'gbp/usd': 'GBP/USD',
                        'dxy': 'DXY', 'dollar': 'DXY',
                        'oil': 'OIL/USD', 'neft': 'OIL/USD',
                        'nasdaq': 'NASDAQ', 'sp500': 'S&P500',
                    }
                    _txt_lower = search_text.lower()
                    for hint, sym_name in _SYMBOL_HINTS.items():
                        if hint in _txt_lower:
                            detected_symbol = sym_name
                            break
                
                with self.lock: bs['ai_requests'].append({
                    'type': module_type, 'symbol': detected_symbol, 'chat_id': uid,
                    'text': user_text, 'image': img_data
                })
                await self.send("🧠 [AI tahlil qilmoqda...]", cid=uid)
                return off

            elif current_state == "wait_tg_api_id" and is_admin:
                parts = t.split()
                if len(parts) >= 2 and parts[0].isdigit():
                    from utils.tg_channel_reader import save_tg_api_to_env
                    save_tg_api_to_env(parts[0], parts[1])
                    self.user_states[uid] = "wait_tg_phone"
                    await self.send(
                        "✅ <code>TG_API_ID</code> va <code>TG_API_HASH</code> <b>.env</b> fayliga saqlandi!\n\n"
                        "📱 Endi Telegram o'quvchi akkauntingiz raqamini yuboring (masalan: <code>+998901234567</code>)\n"
                        "<i>(Yoki hozircha shart bo'lmasa /cancel yozing)</i>",
                        cid=uid
                    )
                    return off
                if not t.strip().isdigit():
                    await self.send("⚠️ <b>TG_API_ID</b> faqat raqamlardan iborat bo'lishi kerak. Qaytadan kiriting:", cid=uid)
                    return off
                self.temp_data[uid] = {"tg_api_id": t.strip()}
                self.user_states[uid] = "wait_tg_api_hash"
                await self.send("🔑 Endi <b>TG_API_HASH</b> qiymatini yuboring:", cid=uid)
                return off

            elif current_state == "wait_tg_api_hash" and is_admin:
                from utils.tg_channel_reader import save_tg_api_to_env
                api_id = self.temp_data.get(uid, {}).get("tg_api_id", "")
                save_tg_api_to_env(api_id, t.strip())
                self.user_states[uid] = "wait_tg_phone"
                await self.send(
                    "✅ <code>TG_API_ID</code> va <code>TG_API_HASH</code> <b>.env</b> fayliga saqlandi!\n\n"
                    "📱 Endi Telegram o'quvchi akkauntingiz raqamini yuboring (masalan: <code>+998901234567</code>)\n"
                    "<i>(Yoki keyinroq ulash uchun /cancel yozing)</i>",
                    cid=uid
                )
                return off

            elif current_state == "wait_tg_phone" and is_admin:
                from utils.tg_channel_reader import start_phone_login
                ok, status = await start_phone_login(uid, t.strip())
                if not ok:
                    self.user_states.pop(uid, None)
                    await self.send(status, cid=uid)
                elif status == "ALREADY_AUTH":
                    self.user_states.pop(uid, None)
                    await self.send("✅ Telegram sessiyasi allaqachon faol! Endi <b>🔍 Kanalni Analiz Qilish</b> dan foydalanishingiz mumkin.", cid=uid)
                else:
                    self.user_states[uid] = "wait_tg_code"
                    await self.send("📩 Telegram'ingizga kelgan 5 xonali tasdiqlash kodini yuboring:", cid=uid)
                return off

            elif current_state == "wait_tg_code" and is_admin:
                from utils.tg_channel_reader import finish_phone_login
                ok, msg_res = await finish_phone_login(uid, code=t.strip())
                if ok:
                    self.user_states.pop(uid, None)
                    await self.send(msg_res, cid=uid)
                elif msg_res == "NEED_2FA":
                    self.user_states[uid] = "wait_tg_2fa"
                    await self.send("🔐 2-bosqichli himoya (2FA) parolingizni yuboring:", cid=uid)
                else:
                    self.user_states.pop(uid, None)
                    await self.send(msg_res, cid=uid)
                return off

            elif current_state == "wait_tg_2fa" and is_admin:
                from utils.tg_channel_reader import finish_phone_login
                ok, msg_res = await finish_phone_login(uid, password=t.strip())
                self.user_states.pop(uid, None)
                await self.send(msg_res, cid=uid)
                return off

            elif current_state == "wait_tg_ch_ref" and is_admin:
                self.temp_data[uid] = {"ch_ref": t.strip()}
                self.user_states[uid] = "wait_tg_ch_query"
                await self.send(
                    "📝 Endi bu kanaldan <b>nimani topish va qanday analiz qilish</b> kerakligini yozing.\n\n"
                    "<i>Masalan: 'Oxirgi 50 ta postdan XAUUSD signallarini va umumiy xulosani chiqarib ber'</i>",
                    cid=uid
                )
                return off

            elif current_state == "wait_tg_ch_query" and is_admin:
                ch_ref = self.temp_data.get(uid, {}).get("ch_ref", "")
                self.user_states.pop(uid, None)
                self.temp_data.pop(uid, None)
                import re as _re
                num_m = _re.search(r"\b(\d{1,3})\b", t)
                limit = int(num_m.group(1)) if num_m else 50
                await self.send(f"⏳ <b>{ch_ref}</b> kanalidan oxirgi {min(max(limit,5),100)} ta post yuklanmoqda...", cid=uid)
                from utils.tg_channel_reader import fetch_channel_messages
                ok, ch_data = await fetch_channel_messages(ch_ref, limit=limit)
                if not ok:
                    if ch_data == "NEED_LOGIN":
                        self.user_states[uid] = "wait_tg_phone"
                        await self.send("⚠️ Telegram sessiyasi ulanmagan. Telefon raqamingizni yuboring (masalan: <code>+998901234567</code>):", cid=uid)
                    else:
                        await self.send(ch_data, cid=uid)
                    return off
                final_prompt = (
                    f"FOYDALANUVCHI TOPSHIRIG'I: {t}\n\n"
                    f"QUYIDA YOPIQ/OCHIQ TELEGRAM KANALIDAN OLINGAN POSTLAR:\n{ch_data}"
                )
                with self.lock:
                    bs['ai_requests'].append({
                        'type': 'chat',
                        'symbol': 'SMC',
                        'chat_id': uid,
                        'text': final_prompt,
                        'image': None
                    })
                await self.send("🤖 Postlar olindi! AI tahlil qilmoqda...", cid=uid)
                return off

            # ── ASOSIY MENYU & MT5 MENYU TUGMALARI ────────────────────────────
            if "📡 Kanal Analizi" in t and is_admin:
                from utils.tg_channel_reader import get_tg_api_credentials, has_session_file, TELETHON_AVAILABLE
                api_id, api_hash = get_tg_api_credentials()
                env_st = "🟢 Sozlangan" if (api_id and api_hash) else "🔴 Kiritilmagan"
                ses_st = "🟢 Ulangan" if has_session_file() else "🔴 Ulanmagan"
                lib_st = "🟢 Bor" if TELETHON_AVAILABLE else "🔴 O'rnatilmagan (pip install telethon)"
                ikb_ch = {'keyboard': [
                    [{'text': "🔑 .env Sozlash (API ID / Hash)"}, {'text': "🔍 Kanalni Analiz Qilish"}],
                    [{'text': "📖 Kanal Analizi Yo'riqnomasi"}],
                    [{'text': "🔙 Asosiy Menyu"}]
                ], 'resize_keyboard': True}
                await self.send(
                    f"📡 <b>TELEGRAM KANAL ANALIZATORI</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 Telethon: {lib_st}\n"
                    f"🔑 .env (API ID/Hash): {env_st}\n"
                    f"📱 Akkaunt sessiyasi: {ses_st}\n\n"
                    f"Quyidagi 3 ta tugmadan birini tanlang:",
                    cid=uid, kb=json.dumps(ikb_ch)
                )
                return off

            elif "🔑 .env Sozlash" in t and is_admin:
                self.user_states[uid] = "wait_tg_api_id"
                await self.send(
                    "🔑 <b>Telegram API (.env) Sozlash</b>\n\n"
                    "<code>my.telegram.org</code> → <i>API development tools</i> dan olgan <b>API ID</b> ni yuboring\n"
                    "<i>(Yoki bir qatorda: <code>12345678 abcdef123456...</code> deb yuborishingiz ham mumkin. Bekor qilish: /cancel)</i>",
                    cid=uid
                )
                return off

            elif "📖 Kanal Analizi Yo'riqnomasi" in t and is_admin:
                guide_text = (
                    "🗺 <b>KANAL ANALIZI — FOYDALANISH YO'L XARITASI</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━\n"
                    "Bu bo'lim yopiq yoki nusxa ko'chirish taqiqlangan Telegram kanallardagi postlarni AI yordamida tahlil qilish uchun mo'ljallangan.\n\n"
                    "<b>1-QADAM: API Kalitlarni Sozlash (bir marta)</b>\n"
                    "• Telegram'ning rasmiy <a href=\"https://my.telegram.org\">my.telegram.org saytiga</a> kiring, telefon raqamingiz va Telegram'ga kelgan kod orqali avtorizatsiyadan o'ting.\n"
                    "• Ochilgan sahifadan <a href=\"https://my.telegram.org/apps\">API development tools bo'limiga</a> o'tib, istalgan nom bilan ilova yarating va <code>App api_id</code> hamda <code>App api_hash</code> qiymatlarini nusxalang.\n"
                    "• Botdagi <b>🔑 .env Sozlash (API ID / Hash)</b> tugmasini bosing va kalitlarni yuboring — bot ularni avtomatik <code>.env</code> fayliga saqlaydi.\n"
                    "• Shundan so'ng bot telefon raqamingizni (<code>+998...</code>) va Telegram'ga kelgan 5 xonali kodni so'raydi (agar akkauntda <a href=\"https://telegram.org/faq#q-what-is-2-step-verification\">2-bosqichli himoya (2FA)</a> yoqilgan bo'lsa, parolni ham kiritasiz). Sessiya saqlanadi va boshqa kod so'ramaydi.\n\n"
                    "<b>2-QADAM: Yopiq Kanalni Analiz Qilish</b>\n"
                    "• <b>🔍 Kanalni Analiz Qilish</b> tugmasini bosing.\n"
                    "• Tahlil qilmoqchi bo'lgan kanalingizning taklif havolasini (<code>https://t.me/+...</code>), <code>@username</code> ini, ID sini (<code>-100...</code>) yoki kanal nomini yuboring (sizning akkauntingiz o'sha kanalga a'zo bo'lishi shart).\n"
                    "• Keyin AI ga vazifa yozing: masalan, <i>'Oxirgi 50 ta postdan XAUUSD signallarini va umumiy xulosani chiqarib ber'</i>.\n\n"
                    "<b>⚠️ Xavfsizlik Tavsiyasi:</b>\n"
                    "• Asosiy akkaunt o'rniga qo'shimcha (zaxira) Telegram raqam bilan kanalga a'zo bo'lib ulash xavfsizroq.\n"
                    "• Bir urinishda 50–100 tadan ortiq post tortmaslik tavsiya etiladi."
                )
                await self.send(guide_text, cid=uid)
                return off

            elif "🔍 Kanalni Analiz Qilish" in t and is_admin:
                from utils.tg_channel_reader import get_tg_api_credentials, TELETHON_AVAILABLE
                if not TELETHON_AVAILABLE:
                    await self.send("❌ <code>telethon</code> o'rnatilmagan. PowerShell'da yangilang:\n<code>.\\.venv_311\\Scripts\\python.exe -m pip install --upgrade -r requirements.txt</code>", cid=uid)
                    return off
                api_id, api_hash = get_tg_api_credentials()
                if not api_id or not api_hash:
                    await self.send("⚠️ Avval <b>🔑 .env Sozlash (API ID / Hash)</b> tugmasi orqali kalitlarni kiriting.", cid=uid)
                    return off
                self.user_states[uid] = "wait_tg_ch_ref"
                await self.send(
                    "🔍 <b>Yopiq / Ochiq Kanalni Analiz Qilish</b>\n\n"
                    "Kanal havolasini (<code>https://t.me/+...</code> yoki <code>@kanal</code>), ID sini (<code>-100...</code>) yoki kanal nomini yuboring:\n"
                    "<i>(Bekor qilish: /cancel)</i>",
                    cid=uid
                )
                return off


            elif "📋 Umumiy Holat" in t and is_admin:
                await self._send_full_status(uid, bs, cfg_full)

            elif "🤖 Robotlar" in t and is_admin:
                await self._send_robots_menu(uid)

            elif "➕ Robot Yuklash" in t and is_admin:
                self.user_states[uid] = "wait_robot_file"
                await self.send(
                    "📤 <b>Yangi Savdo Roboti Yuklash</b>\n\n"
                    "<code>.py</code>, <code>.ex5</code> yoki <code>.mq5</code> faylni shu chatga yuboring.\n"
                    "<i>(Bekor qilish uchun /cancel yozing)</i>",
                    cid=uid
                )

            elif "Hisobga Ulanish" in t and is_admin:
                await self._send_mt5_menu(uid)

            elif "Login / Parol / Server" in t and is_admin:
                self.user_states[uid] = "wait_mt5_login"
                await self.send(
                    "🔑 <b>MetaTrader 5 ga ulanish</b>\n\n"
                    "1/3-qadam: <b>Login (hisob raqami)</b> ni kiriting:\n"
                    "<i>(Bekor qilish uchun /cancel yozing)</i>",
                    cid=uid
                )

            elif "Qayta Ulanish" in t and is_admin:
                login, pwd, srv = self.mt5._saved_creds()
                if login and pwd and srv:
                    ok, msg = self.mt5.connect(login, pwd, srv, save=True)
                    await self.send(f"{'✅' if ok else '❌'} {msg}", cid=uid)
                else:
                    await self.send("⚠️ Saqlangan MT5 ma'lumotlari yo'q. <b>🔑 Login / Parol / Server</b> ni bosing.", cid=uid)
                await self._send_mt5_menu(uid)

            elif "Hisobdan Uzish" in t and is_admin:
                self.mt5.disconnect()
                await self.send("🔌 MT5 hisobidan uzildi.", cid=uid)
                await self._send_mt5_menu(uid)

            elif "Avto-Savdo:" in t and is_admin:
                cur = self.db.get_setting("mt5_auto_trade", "OFF")
                new_val = "OFF" if cur == "ON" else "ON"
                self.db.set_setting("mt5_auto_trade", new_val)
                default_q = str(cfg_full.get("smc", {}).get("min_quality", 75.0))
                min_q = self.db.get_setting("mt5_auto_quality", default_q)
                await self.send(
                    f"🤖 Avto-Savdo rejimi: <b>{'🟢 YOQILDI' if new_val == 'ON' else '🔴 OCHIRILDI'}</b>\n"
                    f"<i>(Faqat sifat ≥{min_q}% signallar avtomatik ochiladi.)</i>",
                    cid=uid
                )
                await self._send_mt5_menu(uid)

            elif "Haftalik Limit" in t and is_admin:
                cur_wk = self.db.get_setting("mt5_weekly_dd_pct", "6.0")
                await self.send(
                    f"📆 <b>Haftalik zarar limiti (Kill-Switch)</b>\nJoriy limit: <b>-{cur_wk}%</b>\n\n"
                    f"Dushanba 00:00 UTC dan beri yopiq + ochiq zarar shu foizga yetsa yangi savdo "
                    f"to'xtaydi (0 = o'chiq). Tanlang:",
                    cid=uid, kb=json.dumps(self.pct_limit_keyboard("mt5_wk_dd", 6, 10, 15))
                )

            elif "Umumiy DD" in t and is_admin:
                cur_tot = self.db.get_setting("mt5_total_dd_pct", "12.0")
                await self.send(
                    f"🛡 <b>Umumiy Drawdown Kill-Switch</b>\nJoriy limit: <b>-{cur_tot}%</b>\n\n"
                    f"Pik equity dan shuncha tushsa kill-switch yoqiladi va equity tiklansa ham yoniq "
                    f"qoladi (0 = o'chiq). Tanlang:",
                    cid=uid, kb=json.dumps(self.pct_limit_keyboard("mt5_tot_dd", 10, 12, 20))
                )

            elif "Instrument limiti" in t and is_admin:
                cur_lim = self.db.get_setting("mt5_max_pos_per_symbol", "1")
                await self.send(
                    f"📊 <b>Instrument limiti</b>\nJoriy holat: <b>{self.pos_limit_label(cur_lim)}</b>\n\n"
                    f"Bitta instrument va bitta yo'nalishda (masalan EUR/USD BUY) bir vaqtda nechta ochiq "
                    f"pozitsiya bo'lishi mumkin? Limitga yetilsa, yangi kirish bloklanadi "
                    f"(har bir MT5 hisob alohida tekshiriladi). Tanlang:",
                    cid=uid, kb=json.dumps(self.pos_limit_keyboard(cur_lim))
                )

            elif "Kunlik Limit" in t and is_admin:
                self.user_states[uid] = "wait_mt5_dd"
                await self.send("📉 Maksimal kunlik zarar limitini % da kiriting (masalan: <code>3.0</code>):", cid=uid)

            elif "Spread Limiti" in t and is_admin:
                self.user_states[uid] = "wait_mt5_spread"
                await self.send("📏 Maksimal ruxsat etilgan spreadni pip da kiriting (masalan: <code>3.5</code>):", cid=uid)

            elif "$ TP / SL" in t and is_admin:
                d_tp = float(self.db.get_setting("mt5_dollar_tp", "0") or 0)
                d_sl = float(self.db.get_setting("mt5_dollar_sl", "0") or 0)
                cur_lbl = f"TP ${d_tp:g} / SL ${d_sl:g}" if (d_tp > 0 or d_sl > 0) else "O'CH (SMC TP/SL)"
                ikb_d = {'inline_keyboard': [
                    [{'text': "💵 TP $1 / SL $1", 'callback_data': "mt5_dtpsl:1:1"},
                     {'text': "💵 TP $2 / SL $1", 'callback_data': "mt5_dtpsl:2:1"}],
                    [{'text': "💵 TP $2 / SL $2", 'callback_data': "mt5_dtpsl:2:2"},
                     {'text': "💵 TP $3 / SL $1.5", 'callback_data': "mt5_dtpsl:3:1.5"}],
                    [{'text': "✍️ Boshqa Summa Yozish", 'callback_data': "mt5_dtpsl_custom"}],
                    [{'text': "🔴 O'chirish (SMC TP/SL)", 'callback_data': "mt5_dtpsl:0:0"}],
                ]}
                await self.send(
                    f"💵 <b>Dollar bo'yicha TP / SL</b>\nJoriy holat: <b>{cur_lbl}</b>\n\n"
                    f"Har bir yangi bitim uchun maqsadli foyda (TP) va zarar (SL) ni tanlang:",
                    cid=uid, kb=json.dumps(ikb_d)
                )

            elif "Ochiq Bitimlar" in t and is_admin:
                await self._send_open_positions(uid)

            elif "Obuna Sozlamalari" in t and is_admin:
                await self._send_sub_admin_settings(uid)

            elif ("Sozlamalar" in t or "Sozlamalarga Qaytish" in t) and is_admin:
                await self.send("⚙️ <b>Bot Sozlamalari:</b>", cid=uid, kb=self._settings_kb(bs))

            elif "zolarni Boshqarish" in t and is_admin:
                cur_mode = self.db.get_setting("access_mode", "PUBLIC")
                mode_emoji = "🔓" if cur_mode == "PUBLIC" else "🔒"
                ikb = {'keyboard': [
                    [{'text': "👥 A'zolar Ro'yxati"}, {'text': "💳 Obuna Sozlamalari"}],
                    [{'text': "🔓 Hammaga Ochiq (PUBLIC)"}, {'text': "🔒 Tanlanganlarga (RESTRICTED)"}],
                    [{'text': "➕ Ruxsat Berish"}, {'text': "⛔ Bloklash"}],
                    [{'text': "🔗 Havolani O'zgartirish"}, {'text': "✍️ Matnni Tahrirlash"}],
                    [{'text': "📢 Signallarni Tarqatish: " + ("🟢 YOQ" if self.db.get_setting("broadcast_signals", "ON") == "ON" else "🔴 O'CH")}],
                    [{'text': "🔙 Sozlamalarga Qaytish"}]
                ], 'resize_keyboard': True}
                await self.send(
                    f"👤 <b>A'zolarni Boshqarish</b>\nJoriy kirish rejimi: {mode_emoji} <b>{cur_mode}</b>\n\nQuyidagilardan birini tanlang:",
                    cid=uid, kb=json.dumps(ikb)
                )

            elif "zolar Ro" in t and is_admin:
                await self._send_users_list(uid)

            elif "Hammaga Ochiq" in t and is_admin:
                self.db.set_setting("access_mode", "PUBLIC")
                await self.send("🔓 <b>Hammaga Ochiq (PUBLIC)</b> rejimi faollashtirildi.", cid=uid)

            elif "Tanlanganlarga" in t and is_admin:
                self.db.set_setting("access_mode", "RESTRICTED")
                await self.send("🔒 <b>Tanlanganlarga Ochiq (RESTRICTED)</b> rejimi faollashtirildi.", cid=uid)

            elif "Ruxsat Berish" in t and is_admin:
                self.user_states[uid] = "wait_whitelist_uid"
                await self.send("➕ Ruxsat bermoqchi bo'lgan foydalanuvchining <b>ID raqamini</b> yuboring:", cid=uid)

            elif "⛔ Bloklash" in t and is_admin:
                self.user_states[uid] = "wait_block_uid"
                await self.send("⛔ Bloklash kerak bo'lgan foydalanuvchining <b>ID raqamini</b> yuboring:", cid=uid)

            elif "Signallarni Tarqatish" in t and is_admin:
                cur_b = self.db.get_setting("broadcast_signals", "ON")
                new_b = "OFF" if cur_b == "ON" else "ON"
                self.db.set_setting("broadcast_signals", new_b)
                st_lbl = "🟢 YOQILDI (ACTIVE a'zolarga signallar boradi)" if new_b == "ON" else "🔴 O'CHIRILDI (Signallar faqat adminlarga boradi)"
                await self.send(f"📢 <b>Signallarni Tarqatish:</b> {st_lbl}", cid=uid)
                return off

            elif "Havolani O'zgartirish" in t and is_admin:
                cur_link = self.db.get_setting("admin_link", "@Madaminjon01")
                self.user_states[uid] = "wait_admin_link"
                await self.send(f"🔗 Joriy havola: <b>{cur_link}</b>\n\nYangi admin havolasini yuboring:", cid=uid)

            elif "Matnni Tahrirlash" in t and is_admin:
                cur_extra = self.db.get_setting("blocked_message_extra", "")
                self.user_states[uid] = "wait_extra_text"
                display = f"\"<i>{cur_extra}</i>\"" if cur_extra else "<i>(bo'sh)</i>"
                await self.send(f"✍️ Joriy qo'shimcha matn: {display}\n\nYangi matn yuboring (/clear — o'chirish):", cid=uid)

            elif "Jonli SMC Trener" in t:
                self.user_states[uid] = "choosing_module"
                ikb = {'keyboard': [
                    [{'text': "📚 Mavzuli Darslar"}, {'text': "🌐 Jonli Misollar"}],
                    [{'text': "❓ Erkin Savol-Javob"}, {'text': "🚪 Chiqish"}]
                ], 'resize_keyboard': True}
                await self.send("👨‍🏫 <b>Jonli SMC Trener</b> rejimi:\n\nQaysi modulni tanlaysiz?", cid=uid, kb=json.dumps(ikb))

            elif any(x in t for x in ["Texnik Tahlil", "Fundamental", "Scalping"]):
                if "Scalp" in t and not is_admin:
                    await self.send("❌ Scalping AI faqat adminlar uchun.", cid=uid)
                    return off
                type_ai = 'fundamental' if 'Fund' in t else ('scalping' if 'Scalp' in t else 'technical')
                if type_ai == 'fundamental':
                    self.user_states[uid] = "in_session"
                    self.user_modules[uid] = "fundamental"
                    await self.send("🌐 <b>Fundamental Tahlil</b> faollashdi.\n\nSavolingizni yozing yoki fayl/rasm yuklang:", cid=uid)
                    return off
                ikb = {'keyboard': [[{'text': f"🔍 Tahlil: {s} ({type_ai.upper()})"} ] for s in sym_list], 'resize_keyboard': True}
                ikb['keyboard'].append([{'text': "🔙 Asosiy Menyu"}])
                await self.send(f"🔍 <b>{type_ai.upper()}</b> uchun instrumentni tanlang:", cid=uid, kb=json.dumps(ikb))

            elif any(x in t for x in ["Chat Assistant", "AI Chat"]):
                self.user_states[uid] = "in_session"
                self.user_modules[uid] = "chat"
                await self.send("💬 <b>AI Chat Assistant</b> faollashdi. Savolingizni yozing:", cid=uid)
                return off

            elif any(x in t for x in ["Hisobot", "Analytics"]):
                await self.send("📈 <i>AI hisobot tuzmoqda...</i>", cid=uid)
                with self.lock: bs['ai_requests'].append({'type': 'analytics', 'symbol': 'ALL', 'chat_id': uid, 'text': 'Full report'})
                return off

            elif "PANIC" in t.upper() and is_admin:
                with self.lock: bs['panic_request'] = True
                res = self.mt5.panic_close_all()
                if res.get("ok"):
                    await self.send(
                        f"🚨 <b>PANIC CLOSE ALL BAJARILDI!</b>\n"
                        f"• Yopilgan pozitsiyalar: <b>{res['closed']} ta</b>\n"
                        f"• Bekor qilingan orderlar: <b>{res['cancelled']} ta</b>",
                        cid=uid
                    )
                else:
                    await self.send(f"🚨 <b>EMERGENCY CALLED!</b> Barcha bot savdolari to'xtatildi!\n<i>(MT5: {res.get('error')})</i>", cid=uid)
                return off

            elif "Risk Status" in t and is_admin:
                acc = self.mt5.get_account_info()
                with self.lock:
                    b = acc["balance"] if acc.get("connected") else bs.get('terminal', {}).get('balance', 0)
                    streak = bs.get('loss_streak', 0)
                dd_line = ""
                ks_blocked = False
                if acc.get("connected"):
                    d_ok, _, dd_st = self.mt5.check_daily_drawdown()
                    w_ok, _, wk_st = self.mt5.check_weekly_drawdown()
                    t_ok, _, tot_st = self.mt5.check_total_drawdown()
                    ks_blocked = not (d_ok and w_ok and t_ok)
                    wk_pnl = float(wk_st.get('closed_pnl', 0) or 0) + float(wk_st.get('floating_pnl', 0) or 0)
                    wk_lim = wk_st.get('limit_pct', 6)
                    tot_lim = tot_st.get('limit_pct', 12)
                    dd_line = (
                        f"📅 Bugungi P&L: <b>${dd_st.get('total_day_pnl', 0):+,.2f}</b> (DD: {dd_st.get('dd_pct', 0)}% / -{dd_st.get('limit_pct', 3)}%)\n"
                        f"📆 Haftalik P&L: <b>${wk_pnl:+,.2f}</b> (zarar: {wk_st.get('dd_pct', 0)}% / " + (f"limit -{wk_lim}%)\n" if wk_lim else "limit o'chiq)\n") +
                        f"🛡 Umumiy DD: <b>-{tot_st.get('dd_pct', 0)}%</b> (" + (f"limit -{tot_lim}%)\n" if tot_lim else "limit o'chiq)\n")
                    )
                msg = (f"⚖️ <b>JORIY RISK HOLATI:</b>\n\n"
                       f"💰 Balans: <b>${b:,.2f}</b>\n"
                       f"{dd_line}"
                       f"📉 Ketma-ket Zararlar: <b>{streak}</b>\n")
                if ks_blocked:
                    msg += "\n🚨 <b>DIQQAT! Kill-switch faol: risk limiti yetgan, yangi savdo bloklangan!</b>"
                elif streak >= 3:
                    msg += "\n⚠️ <b>DIQQAT! Katta ketma-ket zarar! Riskni kamaytiring.</b>"
                else:
                    msg += "\n✅ <b>Holat barqaror. Risk menejmenti nazoratda.</b>"
                await self.send(msg, cid=uid)

            elif "Test Signal" in t and is_admin:
                from datetime import datetime, timezone, timedelta
                uzt = datetime.now(timezone.utc) + timedelta(hours=5)
                self.pending_trade_signals["test"] = {
                    "symbol": "EUR/USD", "direction": "buy",
                    "entry": 1.0500, "sl": 1.0480, "tp1": 1.0520, "tp2": 1.0560,
                    "lot": 0.01, "risk_pct": 2.0, "fixed_lot": True
                }
                msg  = f"🚀 <b>YANGI SIGNAL: EUR/USD (TEST)</b>\n"
                msg += f"━━━━━━━━━━━━━━━━━━━━\n"
                msg += f"🔔 Signal: <b>🟢 BUY (LONG)</b>\n"
                msg += f"💎 Sifat: <code>95.0%</code>\n\n"
                msg += f"📥 1-Kirish: <code>1.0500</code>\n"
                msg += f"📥 2-Kirish: <code>1.0492</code>\n"
                msg += f"🛡 Stop-Loss: <code>1.0480</code>\n\n"
                msg += f"🎯 Maqsadlar:\n"
                msg += f"   1. TP1: <code>1.0520</code>\n"
                msg += f"   2. TP2: <code>1.0560</code>\n"
                msg += f"   3. TP3: <code>1.0600</code>\n\n"
                msg += f"🧠 <b>Asos:</b> SMC BOS UP + FVG + Discount Zone\n"
                msg += f"━━━━━━━━━━━━━━━━━━━━\n"
                msg += f"🕐 <b>UZT:</b> {uzt.strftime('%H:%M')} | 🏛 <b>Terminal:</b> 12:00\n"
                msg += f"━━━━━━━━━━━━━━━━━━━━\n⚡ Titan V27.2 Master"
                
                ikb = {'inline_keyboard': [
                    [
                        {'text': "✅ TP urdi", 'callback_data': "sig_tp:test:EUR/USD"},
                        {'text': "❌ SL urdi", 'callback_data': "sig_sl:test:EUR/USD"},
                        {'text': "⏭ O'tkazdim", 'callback_data': "sig_skip:test:EUR/USD"}
                    ],
                    [
                        {'text': "⚡ Savdo Ochish (0.01 Lot)", 'callback_data': "mt5_open:test"}
                    ]
                ]}
                await self.send(msg, cid=uid, kb=json.dumps(ikb))

            elif "llanma" in t.lower():
                guide = (
                    "📖 <b>GEMINI SMC TITAN V27.2 — Qo'llanma</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━\n"
                    "📊 <b>Texnik Tahlil</b> — SMC strukturani AI izohlaydi.\n"
                    "🌐 <b>Fundamental</b> — Global yangiliklar tahlili.\n"
                    "⚡ <b>Scalping AI</b> — Tezkor M5 signallar (Admin).\n"
                    "🔌 <b>Hisobga Ulanish</b> — MT5 ulash, Avto-savdo, Limitlar.\n"
                    "📊 <b>Ochiq Bitimlar</b> — Jonli P&L, BU va Yopish.\n"
                    "🚨 <b>PANIC CLOSE ALL</b> — Barcha MT5 savdolarni yopish.\n"
                    "━━━━━━━━━━━━━━━━━━━━\n"
                    "💡 <i>Chart rasmi yuborib tahlil qildirish mumkin!</i>"
                )
                await self.send(guide, cid=uid)

            elif "🔍 Tahlil:" in t:
                try:
                    parts = t.split(":")
                    if len(parts) > 1:
                        sub_parts = parts[1].strip().split("(")
                        sym = sub_parts[0].strip()
                        analysis_type = sub_parts[1].replace(")", "").lower().strip() if len(sub_parts) > 1 else "technical"
                        with self.lock: bs['ai_requests'].append({
                            'type': analysis_type, 'symbol': sym,
                            'chat_id': uid, 'text': f"{sym} uchun {analysis_type.upper()} tahlil ber.", 'image': None
                        })
                        await self.send(f"⏳ <b>{sym}</b> uchun {analysis_type.upper()} tahlili tayyorlanmoqda...", cid=uid)
                        return off
                except Exception as e:
                    logger.error(f"Tahlil tugmasi xatosi: {e}")

            elif not t.startswith('/') or m.get('photo'):
                img_data = None
                if m.get('photo'):
                    fid = m['photo'][-1]['file_id']
                    async with sess.get(f"{self.base}/getFile?file_id={fid}", proxy=self.proxy) as gr:
                        if gr.status == 200:
                            fpath = (await gr.json())['result']['file_path']
                            async with sess.get(f"https://api.telegram.org/file/bot{self.cfg['bot_token']}/{fpath}", proxy=self.proxy) as dr:
                                img_data = await dr.read() if dr.status == 200 else None

                if uid not in self.chat_history: self.chat_history[uid] = []
                user_text = t or m.get('caption', '') or "Tahlil."
                self.chat_history[uid].append({'role': 'user', 'text': user_text})
                if len(self.chat_history[uid]) > self.MAX_HISTORY:
                    self.chat_history[uid] = self.chat_history[uid][-self.MAX_HISTORY:]

                detected_symbol = 'KB'
                search_text = user_text
                reply_to = m.get('reply_to_message', {})
                if reply_to:
                    search_text += " " + (reply_to.get('text', '') or reply_to.get('caption', '') or "")
                if search_text:
                    _SYMBOL_HINTS = {
                        'gold': 'XAU/USD', 'xau/usd': 'XAU/USD', 'xau': 'XAU/USD', 'oltin': 'XAU/USD', 'xausd': 'XAU/USD',
                        'silver': 'XAG/USD', 'xag/usd': 'XAG/USD', 'xag': 'XAG/USD', 'kumush': 'XAG/USD',
                        'btc': 'BTC/USDT', 'btc/usdt': 'BTC/USDT', 'bitcoin': 'BTC/USDT',
                        'eth': 'ETH/USDT', 'eth/usdt': 'ETH/USDT', 'ethereum': 'ETH/USDT', 'efir': 'ETH/USDT',
                        'eur': 'EUR/USD', 'eur/usd': 'EUR/USD', 'gbp': 'GBP/USD', 'gbp/usd': 'GBP/USD',
                        'dxy': 'DXY', 'dollar': 'DXY',
                        'oil': 'OIL/USD', 'neft': 'OIL/USD',
                        'nasdaq': 'NASDAQ', 'sp500': 'S&P500',
                    }
                    _txt_lower = search_text.lower()
                    for hint, sym_name in _SYMBOL_HINTS.items():
                        if hint in _txt_lower:
                            detected_symbol = sym_name
                            break

                with self.lock: bs['ai_requests'].append({
                    'type': 'chat', 'symbol': detected_symbol,
                    'chat_id': uid, 'text': user_text, 'image': img_data
                })
                await self.send("⏳ Tahlil boshlandi...", cid=uid)

        return off