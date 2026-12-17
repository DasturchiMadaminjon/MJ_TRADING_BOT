import functools
import logging
import math
import threading
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterator, Optional, Tuple, Dict, List

from utils import lot_sizing, mt5_stats, risk_guard, signal_reconcile, spread_guard

logger = logging.getLogger(__name__)


def history_window_end(now: datetime) -> datetime:
    """`history_deals_get` uchun `date_to`: hozirdan 1 kun keyin.

    Deal vaqti broker SERVER soatida (UTC dan oldinda, masalan UTC+2/+3), shuning uchun
    `date_to = hozirgi UTC` oxirgi ~2-3 soatda yopilgan bitimlarni oynadan tashqarida
    qoldiradi (kunlik zarar chegarasi va statistika yaqinda yopilgan zararni ko'rmaydi).
    """
    return now + timedelta(days=1)

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    mt5 = None
    MT5_AVAILABLE = False


def _synchronized(method):
    """MT5 moduli butun jarayon uchun BITTA ulanish. Hisob almashayotganda boshqa
    oqim (monitor, Telegram, manager) noto'g'ri hisobga tegmasligi uchun qulf."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


class MT5Client:
    """MetaTrader 5 bilan ishlash uchun yagona mijoz (ulanish, lot, savdo, BU, panic)."""

    def __init__(self, db):
        self.db = db
        self._lock = threading.RLock()
        # Adminga yuboriladigan ogohlantirishlar (kill-switch): Telegram ularni drain_alerts() bilan oladi.
        self._alerts = deque()
        # Ixtiyoriy darrov bildirgich (v27.6): fn(matn) -> False bo'lmasa yuborilgan hisoblanadi.
        self._ks_notifier = None
        # Muvaffaqiyatli bitimdan keyin chaqiriladi: on_fill(simvol, "BUY"|"SELL", narx).
        # Soya jurnali (utils/shadow_journal.py) haqiqiy kirish narxi va slippage ni shu yerdan oladi.
        self.on_fill = None
        # Split leg SL->BE o'tmaganda xabar faqat BIR marta yuboriladi: {(login, ticket)}.
        self._be_failed = set()
        self._init_accounts_table()

    def _init_accounts_table(self):
        try:
            self.db._execute_query(
                """
                CREATE TABLE IF NOT EXISTS mt5_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT DEFAULT '',
                    login INTEGER NOT NULL,
                    password TEXT NOT NULL,
                    server TEXT NOT NULL,
                    terminal_path TEXT DEFAULT '',
                    is_active INTEGER DEFAULT 0,
                    auto_copy INTEGER DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(login, server)
                )
                """
            )
            rows = self.db._execute_query("SELECT COUNT(*) FROM mt5_accounts", (), is_fetch=True)
            cnt = int(rows[0][0]) if rows else 0
            if cnt == 0:
                login_str = self.db.get_setting("mt5_login", "").strip()
                password = self.db.get_setting("mt5_password", "")
                server = self.db.get_setting("mt5_server", "").strip()
                if login_str.isdigit() and password and server:
                    self.db._execute_query(
                        """
                        INSERT OR IGNORE INTO mt5_accounts (label, login, password, server, terminal_path, is_active, auto_copy)
                        VALUES (?, ?, ?, ?, '', 1, 1)
                        """,
                        (f"{login_str} ({server})", int(login_str), password, server),
                    )
        except Exception as e:
            logger.error(f"mt5_accounts init xatosi: {e}")

    def is_available(self) -> bool:
        return MT5_AVAILABLE

    def _saved_creds(self) -> Tuple[Optional[int], str, str]:
        login_str = self.db.get_setting("mt5_login", "").strip()
        password = self.db.get_setting("mt5_password", "")
        server = self.db.get_setting("mt5_server", "").strip()
        login = int(login_str) if login_str.isdigit() else None
        return login, password, server

    @_synchronized
    def connect(
        self, login: int, password: str, server: str, save: bool = True, terminal_path: str = ""
    ) -> Tuple[bool, str]:
        if not MT5_AVAILABLE:
            return False, (
                "MetaTrader5 kutubxonasi o'rnatilmagan.\n"
                "PowerShell'da o'rnating:\n"
                "<code>.\\.venv_311\\Scripts\\python.exe -m pip install MetaTrader5</code>"
            )
        try:
            mt5.shutdown()
        except Exception:
            pass

        t_path = (terminal_path or "").strip().strip('"').strip("'")
        info = None
        if t_path:
            ok = mt5.initialize(path=t_path, login=int(login), password=password, server=server)
            if not ok:
                err = mt5.last_error()
                return False, f"MT5 terminaliga ({t_path}) ulanib bo'lmadi: {err}"
            info = mt5.account_info()
        else:
            # 1-usul: avval ochiq terminalga ulanib ko'rish
            if mt5.initialize():
                cur_info = mt5.account_info()
                if cur_info is not None and int(cur_info.login) == int(login):
                    info = cur_info
                else:
                    ok_login = mt5.login(int(login), password=password, server=server)
                    if not ok_login:
                        err = mt5.last_error()
                        return False, (
                            f"MT5 ga ulanib bo'lmadi: {err}\n"
                            f"<i>Tekshiring: 1) Parol to'g'riligi, 2) MT5 terminali ochiqligi, "
                            f"3) Server nomi ({server}) aniq mosligi.</i>"
                        )
                    info = mt5.account_info()
            else:
                # 2-usul: to'g'ridan-to'g'ri initialize(login, password, server)
                ok = mt5.initialize(login=int(login), password=password, server=server)
                if not ok:
                    err = mt5.last_error()
                    return False, (
                        f"MT5 ga ulanib bo'lmadi: {err}\n"
                        f"<i>Tekshiring: 1) Parol to'g'riligi, 2) MT5 terminali ochiqligi, "
                        f"3) Server nomi ({server}) aniq mosligi.</i>"
                    )
                info = mt5.account_info()

        if info is None:
            err = mt5.last_error()
            return False, f"Hisob ma'lumotlari olinmadi: {err}"

        if save:
            self.add_or_update_account(
                int(login), password, server, terminal_path=t_path, set_active=True
            )

        return True, (
            f"Ulandi: <b>{info.login}</b> ({info.server})\n"
            f"Balans: <b>${info.balance:,.2f}</b> | Equity: <b>${info.equity:,.2f}</b>"
        )

    @_synchronized
    def ensure_connected(self) -> Tuple[bool, str]:
        if not MT5_AVAILABLE:
            return False, "MetaTrader5 kutubxonasi o'rnatilmagan."
        if self.db.get_setting("mt5_enabled", "0") != "1":
            return False, "MT5 hisobi ulanmagan."
        info = mt5.account_info()
        if info is not None:
            return True, "OK"
        login, password, server = self._saved_creds()
        if not (login and password and server):
            return False, "MT5 login/parol/server saqlanmagan."
        return self.connect(login, password, server, save=False)

    @_synchronized
    def disconnect(self) -> None:
        self.db.set_setting("mt5_enabled", "0")
        if MT5_AVAILABLE:
            try:
                mt5.shutdown()
            except Exception:
                pass

    @_synchronized
    def get_account_info(self) -> Dict:
        if not MT5_AVAILABLE or self.db.get_setting("mt5_enabled", "0") != "1":
            return {"connected": False}
        ok, _ = self.ensure_connected()
        if not ok:
            return {"connected": False}
        info = mt5.account_info()
        if info is None:
            return {"connected": False}
        return {
            "connected": True,
            "login": info.login,
            "server": info.server,
            "name": info.name,
            "currency": info.currency,
            "balance": float(info.balance),
            "equity": float(info.equity),
            "margin": float(info.margin),
            "free_margin": float(info.margin_free),
            "profit": float(info.profit),
            "leverage": int(info.leverage),
        }

    # ─── Symbol & Spread ───────────────────────────────────────────────────────
    @_synchronized
    def resolve_symbol(self, sym: str) -> Optional[str]:
        if not MT5_AVAILABLE:
            return None
        clean = sym.upper().replace("/", "").strip()
        candidates = [clean]
        if clean.endswith("USDT"):
            candidates.append(clean[:-1])
        if clean == "XAUUSD":
            candidates.extend(["GOLD", "XAUUSDm", "XAUUSD#"])

        for cand in candidates:
            info = mt5.symbol_info(cand)
            if info is not None:
                mt5.symbol_select(cand, True)
                return cand

        all_syms = mt5.symbols_get() or []
        for s in all_syms:
            name_up = s.name.upper()
            for cand in candidates:
                if name_up.startswith(cand):
                    mt5.symbol_select(s.name, True)
                    return s.name
        return None

    @_synchronized
    def check_spread_ex(
        self, mt5_sym: str, sl_distance: Optional[float] = None
    ) -> "spread_guard.SpreadVerdict":
        """Spreadni instrument turiga mos tekshiradi (forex/oltin: pip; kripto/indeks:
        SL masofasi ulushi). Sozlamalar: mt5_max_spread_pips (3.5), mt5_max_spread_sl_pct (10)."""
        max_pips = spread_guard.parse_limit(
            self.db.get_setting("mt5_max_spread_pips", "3.5"), spread_guard.DEFAULT_MAX_PIPS
        )
        max_sl_pct = spread_guard.parse_limit(
            self.db.get_setting("mt5_max_spread_sl_pct", "10"), spread_guard.DEFAULT_MAX_SL_PCT
        )
        info = mt5.symbol_info(mt5_sym)
        if info is None:
            return spread_guard.SpreadVerdict(True, "unknown", 0.0, max_pips, 0.0)
        tick = mt5.symbol_info_tick(mt5_sym)
        price = 0.0
        if tick is not None:
            price = float(getattr(tick, "ask", 0.0) or getattr(tick, "bid", 0.0) or 0.0)
        return spread_guard.evaluate_spread(
            mt5_sym,
            int(info.digits),
            float(getattr(info, "point", 0.0) or 0.0),
            float(info.spread),
            price,
            sl_distance,
            max_pips=max_pips,
            max_sl_pct=max_sl_pct,
        )

    @_synchronized
    def check_spread(self, mt5_sym: str) -> Tuple[bool, float, float]:
        """Eski imzo: (ok, qiymat, limit). Qiymat forex/oltinda pip, boshqalarda foiz."""
        v = self.check_spread_ex(mt5_sym)
        return v.ok, v.value, v.limit

    # ─── Kunlik Zarar Limiti (Daily Drawdown Guard) ───────────────────────────
    @_synchronized
    def check_daily_drawdown(self) -> Tuple[bool, str, Dict]:
        limit_pct = float(self.db.get_setting("mt5_daily_dd_pct", "3.0"))
        acc = self.get_account_info()
        if not acc.get("connected"):
            return False, "MT5 ulanmagan.", {}

        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        deals = mt5.history_deals_get(day_start, history_window_end(now)) or []

        # Depozit/yechish (BALANCE dealari) P&L ga aralashmaydi.
        # Baza = kun boshidagi balans (hozirgi balans emas).
        closed_pnl = mt5_stats.realized_pnl(deals)
        floating_pnl = acc["profit"]
        total_day_pnl, base, change_pct = mt5_stats.daily_pnl_pct(
            acc["balance"], closed_pnl, floating_pnl
        )
        dd_pct = round(-change_pct, 2) if change_pct < 0 else 0.0

        stats = {
            "closed_pnl": round(closed_pnl, 2),
            "floating_pnl": round(floating_pnl, 2),
            "total_day_pnl": round(total_day_pnl, 2),
            "base": round(base, 2),
            "dd_pct": dd_pct,
            "limit_pct": limit_pct,
        }
        if dd_pct >= limit_pct:
            msg = (
                f"Kunlik zarar limiti ({limit_pct}%) ga yetildi: "
                f"<b>-{dd_pct}%</b> (${total_day_pnl:+.2f}). Yangi savdo bloklandi."
            )
            self._alert_once(
                "daily", acc.get("login"), now.strftime("%Y-%m-%d"),
                self._kill_alert("Kunlik zarar limiti", msg, acc.get("login"),
                                 "Yangi savdo ertaga (00:00 UTC) qayta ochiladi."),
            )
            return False, msg, stats
        return True, "OK", stats

    # ─── Haftalik zarar va umumiy drawdown (kill-switch) ──────────────────────
    def drain_alerts(self) -> List[str]:
        """Adminga yuborilishi kerak bo'lgan ogohlantirishlarni olib, navbatni bo'shatadi."""
        out: List[str] = []
        while True:
            try:
                out.append(self._alerts.popleft())
            except IndexError:
                return out

    def _alert_once(self, kind: str, login, period: str, text: str) -> None:
        """Ogohlantirishni bir davr (kun yoki hafta) uchun BIR marta yuboradi / navbatga qo'yadi."""
        key = f"mt5_alert_{kind}_{login}"
        if self.db.get_setting(key, "") == period:
            return
        self.db.set_setting(key, period)
        self._emit_alert(text)

    def set_kill_switch_notifier(self, fn) -> None:
        """Kill-switch matni darrov yuboriladigan funksiya: ``fn(matn)`` (v27.6).

        Funksiya ``False`` qaytarsa yoki istisno ko'tarsa matn navbatda qoladi
        (``drain_alerts`` bilan olinadi); boshqa har qanday natija (True, None) yuborilgan
        hisoblanadi. Chaqiriladigan bo'lmagan qiymat (None, matn) bildirgichni o'chiradi.
        """
        self._ks_notifier = fn if callable(fn) else None

    def _emit_alert(self, text: str) -> None:
        """Matnni bildirgichga beradi; yetkazilmasa navbatga qo'yadi (matn hech qachon yo'qolmaydi)."""
        notifier = self._ks_notifier
        if notifier is not None:
            try:
                if notifier(text) is not False:
                    return
            except Exception as exc:  # bildirgich xatosi savdoni to'xtatmasin
                logger.warning("[MT5] Kill-switch bildirgichi xatosi: %s", type(exc).__name__)
        self._alerts.append(text)

    def _notify_kill_switch(self, kind: str, msg: str) -> None:
        """Kill-switch ogohlantirishini kun (haftalik uchun hafta) davomida BIR marta yuboradi (v27.6)."""
        now = datetime.now(timezone.utc)
        if kind == "weekly":
            period = risk_guard.week_start_utc(now).strftime("%Y-%m-%d")
        else:
            period = now.strftime("%Y-%m-%d")
        key = f"mt5_ks_alert_{kind}"
        try:
            if self.db.get_setting(key, "") == period:
                return
            self.db.set_setting(key, period)
        except Exception as exc:  # sozlamalar bazasi xatosi ogohlantirishni yashirmasin
            logger.warning("[MT5] Kill-switch belgisi saqlanmadi: %s", type(exc).__name__)
        self._emit_alert(f"🚨 <b>KILL-SWITCH ({str(kind).upper()}):</b>\n{msg}")

    @staticmethod
    def _kill_alert(title: str, reason: str, login, footer: str) -> str:
        return (
            f"🚨 <b>KILL-SWITCH: {title}</b>\n\n{reason}\n"
            f"🏦 Hisob: <code>{login}</code>\n\n<i>{footer}</i>"
        )

    @_synchronized
    def risk_snapshot(self) -> Dict:
        """Dashboard uchun: kunlik / haftalik / umumiy drawdown holati va kill-switch.

        Uchala tekshiruvni (ular ham pik/latch ni yangilaydi va ogohlantirishni kun/hafta
        davomida bir marta navbatga qo'yadi) chaqiradi, shuning uchun chegara savdo urinishini
        kutmasdan ham sezilib, adminga darhol xabar ketadi. Hisob raqami qaytarilmaydi.
        """
        snap: Dict = {
            "connected": False,
            "kill_switch": False,
            "blocked": [],
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        }
        acc = self.get_account_info()
        if not acc.get("connected"):
            return snap
        snap["connected"] = True
        guards = (
            ("daily", self.check_daily_drawdown()),
            ("weekly", self.check_weekly_drawdown()),
            ("total", self.check_total_drawdown()),
        )
        for name, (ok, _msg, st) in guards:
            snap[name] = {
                "ok": bool(ok),
                "dd_pct": float(st.get("dd_pct", 0.0) or 0.0),
                "limit_pct": float(st.get("limit_pct", 0.0) or 0.0),
            }
            if not ok:
                snap["blocked"].append(name)
        total = snap["total"]
        total["equity"] = float(guards[2][1][2].get("equity", acc.get("equity", 0.0)) or 0.0)
        total["peak_equity"] = float(guards[2][1][2].get("peak_equity", 0.0) or 0.0)
        total["kill_switch"] = bool(guards[2][1][2].get("kill_switch", False))
        snap["kill_switch"] = bool(snap["blocked"])
        return snap

    @_synchronized
    def check_weekly_drawdown(self) -> Tuple[bool, str, Dict]:
        """Dushanbadan (00:00 UTC) beri yopiq + ochiq zarar haftalik limitdan oshmaganini tekshiradi.

        Limit: mt5_weekly_dd_pct (standart 6.0, 0 = o'chiq). Deposit/yechish zarar hisoblanmaydi.
        """
        limit_pct = risk_guard.parse_pct(self.db.get_setting("mt5_weekly_dd_pct", "6.0"), 6.0)
        if limit_pct <= 0:
            return True, "OK", {"limit_pct": 0.0}
        acc = self.get_account_info()
        if not acc.get("connected"):
            return False, "MT5 ulanmagan.", {}

        now = datetime.now(timezone.utc)
        start = risk_guard.week_start_utc(now)
        deals = mt5.history_deals_get(start, history_window_end(now)) or []
        closed_pnl = mt5_stats.realized_pnl(deals)
        floating_pnl = acc["profit"]
        _total, base, _chg = mt5_stats.daily_pnl_pct(acc["balance"], closed_pnl, floating_pnl)
        ok, loss_pct, why = risk_guard.weekly_loss_status(closed_pnl, floating_pnl, base, limit_pct)
        stats = {
            "closed_pnl": round(closed_pnl, 2),
            "floating_pnl": round(floating_pnl, 2),
            "base": round(base, 2),
            "dd_pct": round(loss_pct, 2),
            "limit_pct": limit_pct,
            "week_start": start.strftime("%Y-%m-%d"),
        }
        if not ok:
            self._alert_once(
                "weekly", acc["login"], start.strftime("%Y-%m-%d"),
                self._kill_alert("Haftalik zarar limiti", why, acc["login"],
                                 "Yangi savdo keyingi dushanba 00:00 UTC (Toshkentda 05:00) da qayta ochiladi."),
            )
        return ok, why, stats

    @_synchronized
    def check_total_drawdown(self) -> Tuple[bool, str, Dict]:
        """Pik equity dan umumiy drawdown kill-switch (har hisob uchun alohida).

        Pik (mt5_peak_equity_<login>) faqat oshganda yangilanadi. Limit (mt5_total_dd_pct,
        standart 12.0, 0 = o'chiq) ga yetilsa kill-switch yoqiladi (mt5_kill_switch_<login>)
        va equity tiklansa ham yoniq qoladi: o'chirish uchun
        ``python scripts/risk_guard_settings.py kill_reset`` (pik qayta boshlanadi).
        """
        limit_pct = risk_guard.parse_pct(self.db.get_setting("mt5_total_dd_pct", "12.0"), 12.0)
        if limit_pct <= 0:
            return True, "OK", {"limit_pct": 0.0}
        acc = self.get_account_info()
        if not acc.get("connected"):
            return False, "MT5 ulanmagan.", {}

        login = acc["login"]
        peak_key = f"mt5_peak_equity_{login}"
        latch_key = f"mt5_kill_switch_{login}"
        stored_peak = risk_guard.parse_pct(self.db.get_setting(peak_key, "0"), 0.0)
        ok, dd_pct, new_peak, why = risk_guard.total_drawdown_status(
            acc["equity"], stored_peak, limit_pct
        )
        if new_peak > stored_peak + 1e-9:
            self.db.set_setting(peak_key, f"{new_peak:.2f}")
        latched = self.db.get_setting(latch_key, "") == "1"
        stats = {
            "equity": round(acc["equity"], 2),
            "peak_equity": round(new_peak, 2),
            "dd_pct": round(dd_pct, 2),
            "limit_pct": limit_pct,
            "kill_switch": latched or not ok,
        }
        reset_hint = "Tiklash: python scripts/risk_guard_settings.py kill_reset"
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if not ok:
            if not latched:
                self.db.set_setting(latch_key, "1")
            self._alert_once(
                "total", login, today, self._kill_alert("Umumiy drawdown", why, login, reset_hint)
            )
            return False, f"{why} {reset_hint}", stats
        if latched:
            msg = (
                f"Umumiy drawdown kill-switch yoniq (pikdan -{dd_pct:.1f}%). "
                f"Tiklash uchun: python scripts/risk_guard_settings.py kill_reset"
            )
            self._alert_once(
                "total", login, today, self._kill_alert("Umumiy drawdown", msg, login, reset_hint)
            )
            return False, msg, stats
        return True, "OK", stats

    @staticmethod
    def _step_decimals(step: float) -> int:
        """Hajm qadamining kasr xonalari soni (0.001 -> 3, 0.01 -> 2, 1 -> 0)."""
        exponent = Decimal(str(step)).normalize().as_tuple().exponent
        return max(0, -int(exponent))

    @staticmethod
    def split_volume_for_targets(volume, targets, vol_min, vol_step) -> List[tuple]:
        """Hajmni TP darajalari bo'yicha leglarga bo'ladi: [(yorliq, narx, hajm), ...].

        Hajm `vol_step` qadamlari butun soniga aylantiriladi va teng bo'linadi; qoldiq birinchi
        leglarga beriladi (0.020 / 3 = 0.007, 0.007, 0.006). Har leg kamida `vol_min` bo'lishi
        shart, shuning uchun leglar soni kamayishi mumkin (XM qadam 0.01: 0.03 -> 3 leg,
        0.02 -> TP1 + TP2, 0.01 -> faqat TP2). Hajm minimaldan kichik bo'lsa [] qaytadi.
        """
        step = float(vol_step) or 0.01
        decimals = MT5Client._step_decimals(step)
        units = int(round(float(volume) / step))
        min_units = max(1, int(math.ceil(float(vol_min) / step - 1e-9)))
        n_targets = len(targets)
        if n_targets == 0 or units < min_units:
            return []
        legs_count = min(n_targets, units // min_units)
        if legs_count == 1:
            label, price = targets[1] if n_targets >= 2 else targets[0]
            return [(label, price, round(units * step, decimals))]
        base, extra = divmod(units, legs_count)
        return [
            (label, price, round((base + (1 if i < extra else 0)) * step, decimals))
            for i, (label, price) in enumerate(targets[:legs_count])
        ]

    # ─── Lot Hisoblash (Real Balance / Equity) ────────────────────────────────
    @staticmethod
    def _tick_params(info) -> Tuple[float, float]:
        """(tick_size, 1 tick zarar qiymati). Zarar uchun tick_value_loss afzal."""
        t_size = float(getattr(info, "trade_tick_size", 0.0) or 0.0) or float(
            getattr(info, "point", 0.0) or 0.0
        )
        t_val = float(getattr(info, "trade_tick_value_loss", 0.0) or 0.0) or float(
            getattr(info, "trade_tick_value", 0.0) or 0.0
        )
        return t_size, t_val

    @_synchronized
    def calculate_lot_ex(
        self, sym: str, entry: float, sl: float, risk_perc: float
    ) -> Tuple[Optional[float], str]:
        """Risk foiziga mos lot va sabab. Lot None bo'lsa, savdo ochilmasin."""
        acc = self.get_account_info()
        if not acc.get("connected"):
            return None, "MT5 ulanmagan."
        mt5_sym = self.resolve_symbol(sym)
        if not mt5_sym:
            return None, f"{sym} instrumenti topilmadi."
        info = mt5.symbol_info(mt5_sym)
        if info is None:
            return None, f"{mt5_sym} ma'lumoti olinmadi."

        t_size, t_val = self._tick_params(info)
        base_capital = min(acc["balance"], acc["equity"])
        return lot_sizing.lot_for_risk(
            base_capital,
            float(risk_perc),
            abs(float(entry) - float(sl)),
            t_size,
            t_val,
            float(info.volume_min) or 0.01,
            float(info.volume_max) or 100.0,
            float(info.volume_step) or 0.01,
        )

    @_synchronized
    def calculate_lot(
        self, sym: str, entry: float, sl: float, risk_perc: float
    ) -> Optional[float]:
        """Lot pastga yaxlitlanadi; minimal lot ham riskka sig'masa None."""
        lot, why = self.calculate_lot_ex(sym, entry, sl, risk_perc)
        if lot is None:
            logger.warning(f"calculate_lot: {sym} savdo ochilmaydi: {why}")
        return lot

    # ─── Savdo Ochish / Boshqarish ─────────────────────────────────────────────
    def _filling_mode(self, info) -> int:
        fm = int(getattr(info, "filling_mode", 0))
        if fm & 2:
            return mt5.ORDER_FILLING_IOC
        if fm & 1:
            return mt5.ORDER_FILLING_FOK
        return mt5.ORDER_FILLING_RETURN

    @classmethod
    def _position_items(cls, positions) -> List[Dict]:
        """Ochiq pozitsiyalarni risk_guard kutadigan lug'atlarga aylantiradi."""
        items = []
        for p in positions:
            info = mt5.symbol_info(p.symbol)
            t_size, t_val = cls._tick_params(info) if info is not None else (0.0, 0.0)
            items.append({
                "side": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                "volume": float(p.volume),
                "entry": float(p.price_open),
                "sl": float(getattr(p, "sl", 0.0) or 0.0),
                "tick_size": t_size,
                "tick_value": t_val,
            })
        return items

    @_synchronized
    def open_trade(
        self,
        sym: str,
        direction: str,
        lot: Optional[float],
        sl: float,
        tp: float,
        comment: str = "Titan V27.2",
        risk_perc: Optional[float] = None,
        dollar_basis_vol: Optional[float] = None,
    ) -> Dict:
        """Savdo ochadi.

        risk_perc berilsa, lot SHU hisobning joriy kapitalidan hisoblanadi.
        Aks holda berilgan lot ishlatiladi, lekin shu hisob uchun xavfli bo'lsa
        (mt5_max_risk_pct, standart 3%) savdo bloklanadi.

        dollar_basis_vol (TP-split): signalning BUTUN hajmi. `$-SL` shu hajm bo'yicha
        hisoblanadi (har leg uchun alohida emas: 3 leg = 3 baravar xavf bo'lmasin), `$-TP`
        esa qo'llanmaydi: TP1/TP2/TP3 narxlari signaldan olinadi.
        """
        if lot is None and not risk_perc:
            return {"ok": False, "error": "Lot ham, risk foizi ham berilmagan."}

        # Kitob qoidasi: Stop-Loss HAR DOIM qo'yiladi (SNB 2015 misoli). SL yo'q = savdo yo'q.
        try:
            sl_ok = float(sl) > 0 and float(sl) == float(sl) and float(sl) != float("inf")
        except (TypeError, ValueError):
            sl_ok = False
        if not sl_ok:
            return {"ok": False, "error": "Stop-Loss majburiy: SL siz savdo ochilmaydi (kitob qoidasi)."}

        ok, msg = self.ensure_connected()
        if not ok:
            return {"ok": False, "error": msg}

        dd_ok, dd_msg, dd_stats = self.check_daily_drawdown()
        if not dd_ok:
            return {"ok": False, "error": dd_msg}
        wk_ok, wk_msg, wk_stats = self.check_weekly_drawdown()
        if not wk_ok:
            return {"ok": False, "error": wk_msg}
        tot_ok, tot_msg, _tot_stats = self.check_total_drawdown()
        if not tot_ok:
            return {"ok": False, "error": tot_msg}

        mt5_sym = self.resolve_symbol(sym)
        if not mt5_sym:
            return {"ok": False, "error": f"MT5 da <code>{sym}</code> instrumenti topilmadi."}

        info = mt5.symbol_info(mt5_sym)
        tick = mt5.symbol_info_tick(mt5_sym)
        if info is None or tick is None:
            return {"ok": False, "error": f"{mt5_sym} narxi olinmadi."}

        is_buy = direction.lower() == "buy"
        price = float(tick.ask if is_buy else tick.bid)
        sl_dist = abs(price - float(sl)) if sl else 0.0

        sp = self.check_spread_ex(mt5_sym, sl_dist)
        if not sp.ok:
            return {"ok": False, "error": sp.message}

        digits = int(info.digits)
        step = float(info.volume_step) or 0.01
        vol_min = float(info.volume_min)
        vol_max = float(info.volume_max)

        # Hajm va risk shu HISOBNING o'z kapitaliga qarab tekshiriladi
        acc = mt5.account_info()
        equity = min(float(acc.balance), float(acc.equity)) if acc is not None else 0.0
        t_size, t_val = self._tick_params(info)
        cap_pct = float(self.db.get_setting("mt5_max_risk_pct", "3.0"))

        if risk_perc:
            vol, why = lot_sizing.lot_for_risk(
                equity, float(risk_perc), sl_dist, t_size, t_val, vol_min, vol_max, step
            )
            if vol is None:
                return {"ok": False, "error": f"Lot hisoblanmadi: {why}"}
            cap_pct = max(cap_pct, float(risk_perc))
        else:
            vol = round(round(float(lot) / step) * step, self._step_decimals(step))
            vol = max(vol_min, min(vol_max, vol))

        allowed, risk_usd, _pct, why = lot_sizing.risk_check(
            vol, equity, sl_dist, t_size, t_val, cap_pct
        )
        if not allowed:
            return {"ok": False, "error": f"Risk limiti: {why} Savdo bloklandi."}

        final_sl = float(sl)
        final_tp = float(tp)
        try:
            d_tp_usd = float(self.db.get_setting("mt5_dollar_tp", "0") or 0)
            d_sl_usd = float(self.db.get_setting("mt5_dollar_sl", "0") or 0)
        except (TypeError, ValueError):
            d_tp_usd, d_sl_usd = 0.0, 0.0

        basis_vol = float(dollar_basis_vol) if dollar_basis_vol else vol
        if dollar_basis_vol:
            d_tp_usd = 0.0  # split legda TP signal narxlaridan olinadi
        if (d_tp_usd > 0 or d_sl_usd > 0) and t_size > 0 and t_val > 0 and basis_vol > 0:
            point_val = float(getattr(info, "point", 0.0) or 0.0)
            stops_lvl = float(getattr(info, "trade_stops_level", 0) or 0.0)
            min_stop = stops_lvl * point_val * 1.05 if (stops_lvl > 0 and point_val > 0) else 0.0
            if d_sl_usd > 0:
                sl_d = max((d_sl_usd / (t_val * basis_vol)) * t_size, min_stop)
                final_sl = (price - sl_d) if is_buy else (price + sl_d)
            if d_tp_usd > 0:
                tp_d = max((d_tp_usd / (t_val * basis_vol)) * t_size, min_stop)
                final_tp = (price + tp_d) if is_buy else (price - tp_d)

        # $-SL yoki brokerning minimal masofasi SL ni o'zgartirgan bo'lishi mumkin:
        # risk limiti YAKUNIY SL bo'yicha qayta tekshiriladi (aks holda aylanib o'tiladi).
        final_dist = abs(price - final_sl)
        if abs(final_dist - sl_dist) > 1e-12:
            allowed, risk_usd, _pct, why = lot_sizing.risk_check(
                vol, equity, final_dist, t_size, t_val, cap_pct
            )
            if not allowed:
                return {
                    "ok": False,
                    "error": f"Risk limiti ($-SL / minimal masofa bilan): {why} Savdo bloklandi.",
                }

        # Kunlik zarar byudjeti: bugungi zarar + shu savdo SL ga yetsa limitdan oshmasin.
        if risk_guard.parse_pct(self.db.get_setting("mt5_daily_dd_precheck", "1"), 1.0) > 0:
            budget_ok, _left, why = risk_guard.day_budget_check(
                float(dd_stats.get("total_day_pnl", 0.0)),
                float(dd_stats.get("base", 0.0)),
                float(dd_stats.get("limit_pct", 0.0)),
                risk_usd,
            )
            if not budget_ok:
                return {"ok": False, "error": f"{why} Savdo bloklandi."}
            # Haftalik zarar byudjeti (kunlik bilan bir xil mantiq): shu hafta zarari + shu
            # savdo SL ga yetsa haftalik limitdan oshmasin (limit 0 yoki ma'lumot yo'q = o'chiq).
            wk_limit = float(wk_stats.get("limit_pct", 0.0) or 0.0)
            wk_pnl = float(wk_stats.get("closed_pnl", 0.0)) + float(
                wk_stats.get("floating_pnl", 0.0)
            )
            wk_budget_ok, _wk_left, wk_why = risk_guard.week_budget_check(
                wk_pnl, float(wk_stats.get("base", 0.0)), wk_limit, risk_usd
            )
            if not wk_budget_ok:
                return {"ok": False, "error": f"{wk_why} Savdo bloklandi."}

        # Umumiy ochiq risk: hamma pozitsiya SL ga yetsa ham hisob xavfsiz qolsin.
        max_open_pct = risk_guard.parse_pct(
            self.db.get_setting("mt5_max_open_risk_pct", "6.0"), 6.0
        )
        if max_open_pct > 0:
            open_positions = mt5.positions_get()
            if open_positions is None:
                return {
                    "ok": False,
                    "error": "Ochiq pozitsiyalarni o'qib bo'lmadi: umumiy risk "
                    "tekshirilmadi. Savdo bloklandi.",
                }
            open_usd = risk_guard.open_risk_total(
                self._position_items(open_positions),
                unknown_usd=equity * cap_pct / 100.0,
            )
            total_ok, _total_pct, why = risk_guard.total_risk_check(
                open_usd, risk_usd, equity, max_open_pct
            )
            if not total_ok:
                return {"ok": False, "error": f"{why} Savdo bloklandi."}

        req = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": mt5_sym,
            "volume": vol,
            "type": mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL,
            "price": price,
            "sl": round(final_sl, digits),
            "tp": round(final_tp, digits),
            "deviation": 30,
            "magic": 272026,
            "comment": comment[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self._filling_mode(info),
        }

        res = mt5.order_send(req)
        if res is None:
            return {"ok": False, "error": f"order_send xatosi: {mt5.last_error()}"}
        if res.retcode != mt5.TRADE_RETCODE_DONE:
            return {"ok": False, "error": f"MT5 rad etdi ({res.retcode}): {res.comment}"}

        fill_price = float(res.price or price)
        if self.on_fill is not None:
            try:
                self.on_fill(mt5_sym, "BUY" if is_buy else "SELL", fill_price)
            except Exception as exc:  # jurnal xatosi savdoni buzmasligi kerak
                logger.warning("[MT5] on_fill ilgagi xatosi: %s", type(exc).__name__)

        return {
            "ok": True,
            "ticket": int(res.order),
            "symbol": mt5_sym,
            "volume": vol,
            "price": fill_price,
            "sl": req["sl"],
            "tp": req["tp"],
        }

    @_synchronized
    def get_open_positions(self) -> List[Dict]:
        ok, _ = self.ensure_connected()
        if not ok:
            return []
        positions = mt5.positions_get() or []
        out = []
        for p in positions:
            out.append({
                "ticket": int(p.ticket),
                "symbol": p.symbol,
                "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                "volume": float(p.volume),
                "price_open": float(p.price_open),
                "price_current": float(p.price_current),
                "sl": float(p.sl),
                "tp": float(p.tp),
                "profit": float(p.profit),
                "magic": int(getattr(p, "magic", 0)),
                "comment": p.comment,
            })
        return out

    @_synchronized
    def close_position(self, ticket: int, volume: Optional[float] = None) -> Tuple[bool, str]:
        ok, msg = self.ensure_connected()
        if not ok:
            return False, msg
        pos_list = mt5.positions_get(ticket=int(ticket))
        if not pos_list:
            return False, f"#{ticket} pozitsiyasi topilmadi."
        p = pos_list[0]
        info = mt5.symbol_info(p.symbol)
        tick = mt5.symbol_info_tick(p.symbol)
        if info is None or tick is None:
            return False, "Bozor narxi olinmadi."

        is_buy = p.type == mt5.POSITION_TYPE_BUY
        close_vol = float(volume) if volume else float(p.volume)
        step = float(info.volume_step) or 0.01
        close_vol = round(round(close_vol / step) * step, 2)
        close_vol = max(float(info.volume_min), min(float(p.volume), close_vol))

        req = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": p.symbol,
            "volume": close_vol,
            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
            "position": int(p.ticket),
            "price": float(tick.bid if is_buy else tick.ask),
            "deviation": 30,
            "magic": 272026,
            "comment": "Titan Close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self._filling_mode(info),
        }
        res = mt5.order_send(req)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            err = res.comment if res else mt5.last_error()
            return False, f"Yopishda xato: {err}"
        return True, f"#{ticket} ({p.symbol}, {close_vol} Lot) yopildi."

    @_synchronized
    def modify_sl_tp(self, ticket: int, sl: Optional[float] = None, tp: Optional[float] = None) -> Tuple[bool, str]:
        ok, msg = self.ensure_connected()
        if not ok:
            return False, msg
        pos_list = mt5.positions_get(ticket=int(ticket))
        if not pos_list:
            return False, f"#{ticket} pozitsiyasi topilmadi."
        p = pos_list[0]
        info = mt5.symbol_info(p.symbol)
        digits = int(info.digits) if info else 5

        new_sl = round(float(sl), digits) if sl is not None else float(p.sl)
        new_tp = round(float(tp), digits) if tp is not None else float(p.tp)

        req = {
            "action": mt5.TRADE_ACTION_SLTP,
            "symbol": p.symbol,
            "position": int(p.ticket),
            "sl": new_sl,
            "tp": new_tp,
        }
        res = mt5.order_send(req)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            err = res.comment if res else mt5.last_error()
            return False, f"SL/TP o'zgartirishda xato: {err}"
        return True, f"#{ticket} ({p.symbol}) SL → <code>{new_sl}</code> ga o'tkazildi."

    @_synchronized
    def move_to_breakeven(self, ticket: int) -> Tuple[bool, str]:
        ok, msg = self.ensure_connected()
        if not ok:
            return False, msg
        pos_list = mt5.positions_get(ticket=int(ticket))
        if not pos_list:
            return False, f"#{ticket} pozitsiyasi topilmadi."
        p = pos_list[0]
        return self.modify_sl_tp(ticket, sl=float(p.price_open))

    @_synchronized
    def panic_close_all(self) -> Dict:
        ok, msg = self.ensure_connected()
        if not ok:
            return {"ok": False, "error": msg, "closed": 0, "cancelled": 0}

        closed = 0
        cancelled = 0
        errors = []

        for p in (mt5.positions_get() or []):
            c_ok, c_msg = self.close_position(int(p.ticket))
            if c_ok:
                closed += 1
            else:
                errors.append(c_msg)

        for o in (mt5.orders_get() or []):
            res = mt5.order_send({"action": mt5.TRADE_ACTION_REMOVE, "order": int(o.ticket)})
            if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                cancelled += 1
            else:
                errors.append(f"Order #{o.ticket} bekor qilinmadi")

        return {"ok": True, "closed": closed, "cancelled": cancelled, "errors": errors}

    # ─── Auto-Breakeven & TP1 50% Partial Close ───────────────────────────────
    @_synchronized
    def connected_login(self) -> Optional[int]:
        """Hozir MT5 ga ulangan hisob raqami; ulanmagan yoki noma'lum bo'lsa None."""
        if not MT5_AVAILABLE:
            return None
        try:
            info = mt5.account_info()
        except Exception:
            return None
        raw = getattr(info, "login", None) if info is not None else None
        try:
            return int(raw) if raw else None
        except (TypeError, ValueError):
            return None

    def _breakeven_split_leg(self, tr, p, tp1: float, entry: float, is_buy: bool) -> Optional[str]:
        """TP-split leg (TP2/TP3): TP1 ga yetganda qisman yopilmaydi, faqat SL -> kirish.

        SL kirishdan yaxshi bo'lsa tegilmaydi; broker "No changes" desa bajarilgan hisoblanadi;
        boshqa xatoda leg tp1_done=0 qoladi va keyingi siklda qayta uriniladi (Telegramga
        xabar faqat birinchi muvaffaqiyatsizlikda va muvaffaqiyat bo'lganda boradi).
        """
        ticket, row_login = int(tr["ticket"]), tr["login"]
        key = (row_login, ticket)
        head = (
            f"🛡 <b>Auto-Breakeven (Split)</b>\n"
            f"#{ticket} <b>{p.symbol}</b> TP1 (<code>{tp1}</code>) ga yetdi!\n"
            f"• Split leg: qisman yopilmaydi\n"
        )
        cur_sl = float(getattr(p, "sl", 0) or 0)
        if cur_sl > 0 and ((cur_sl >= entry) if is_buy else (cur_sl <= entry)):
            self.db.mark_mt5_tp1_done(ticket, login=row_login)
            self._be_failed.discard(key)
            return head + f"• SL allaqachon kirishdan yaxshi (<code>{cur_sl}</code>): o'zgartirilmadi"

        bu_ok, bu_msg = self.modify_sl_tp(ticket, sl=entry)
        if bu_ok or (not bu_ok and "no changes" in str(bu_msg).lower()):
            self.db.mark_mt5_tp1_done(ticket, login=row_login)
            self._be_failed.discard(key)
            return head + f"• SL → Kirish narxiga (<code>{entry}</code>): ✅"

        if key in self._be_failed:
            return None  # allaqachon xabar berilgan: har 5 daqiqada takrorlanmasin
        self._be_failed.add(key)
        return head + (
            f"• SL → Kirish narxiga (<code>{entry}</code>) o'tmadi: {bu_msg}\n"
            f"• Keyingi siklda qayta uriniladi."
        )

    @_synchronized
    def process_breakeven_and_partial(self) -> List[str]:
        """Ulangan hisobning kuzatuvdagi bitimlari uchun Auto-BU va TP1 da 50% yopish.

        Boshqa hisobning bitimlariga tegilmaydi: ular o'sha hisobga qaytilganda qayta ishlanadi
        (aks holda hisob almashganda ular "yopilgan" deb kuzatuvdan o'chib ketardi).
        TP-split leglari (`no_partial`) 50% yopilmaydi: faqat SL kirishga suriladi.
        `positions_get()` None qaytarsa (o'qib bo'lmadi) sikl o'tkazib yuboriladi: kuzatuv
        o'chirilmaydi.
        """
        events = []
        ok, _ = self.ensure_connected()
        if not ok:
            return events

        tracked = self.db.get_active_mt5_trades(login=self.connected_login())
        if not tracked:
            return events

        positions = mt5.positions_get()
        if positions is None:
            logger.warning("[MT5] positions_get() o'qilmadi: BU kuzatuvi bu siklda o'tkazib yuborildi.")
            return events
        open_map = {int(p.ticket): p for p in positions}
        for tr in tracked:
            ticket = int(tr["ticket"])
            row_login = tr["login"]
            p = open_map.get(ticket)
            if p is None:
                self.db.delete_mt5_trade(ticket, login=row_login)
                self._be_failed.discard((row_login, ticket))
                continue

            if tr["tp1_done"]:
                continue

            tp1 = float(tr["tp1"] or 0)
            entry = float(tr["entry"] or p.price_open)
            if tp1 <= 0:
                continue

            is_buy = p.type == mt5.POSITION_TYPE_BUY
            cur_price = float(p.price_current)
            hit_tp1 = (cur_price >= tp1) if is_buy else (cur_price <= tp1)

            if hit_tp1 and tr.get("no_partial"):
                event = self._breakeven_split_leg(tr, p, tp1, entry, is_buy)
                if event:
                    events.append(event)
                continue

            if hit_tp1:
                info = mt5.symbol_info(p.symbol)
                vol_min = float(info.volume_min) if info else 0.01
                step = float(info.volume_step) if info else 0.01
                half_vol = round(round((float(p.volume) * 0.5) / step) * step, 2)

                partial_msg = "Hajm kichik bo'lgani uchun qisman yopilmadi"
                if half_vol >= vol_min and (float(p.volume) - half_vol) >= vol_min:
                    c_ok, c_msg = self.close_position(ticket, volume=half_vol)
                    partial_msg = f"50% ({half_vol} Lot) yopildi" if c_ok else c_msg

                bu_ok, bu_msg = self.modify_sl_tp(ticket, sl=entry)
                self.db.mark_mt5_tp1_done(ticket, login=row_login)
                events.append(
                    f"🛡 <b>Auto-Breakeven & Partial Close</b>\n"
                    f"#{ticket} <b>{p.symbol}</b> TP1 (<code>{tp1}</code>) ga yetdi!\n"
                    f"• {partial_msg}\n"
                    f"• SL → Kirish narxiga (<code>{entry}</code>): {'✅' if bu_ok else bu_msg}"
                )

        return events

    @_synchronized
    def get_positions_by_magic(self, magic: int) -> list:
        ok, _ = self.ensure_connected()
        if not ok:
            return []
        res = []
        for p in (mt5.positions_get() or []):
            if int(getattr(p, "magic", 0)) == int(magic):
                res.append({
                    "ticket": p.ticket,
                    "symbol": p.symbol,
                    "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                    "volume": float(p.volume),
                    "price_open": float(p.price_open),
                    "profit": float(p.profit),
                    "magic": int(getattr(p, "magic", 0)),
                    "comment": getattr(p, "comment", ""),
                })
        return res

    @_synchronized
    def close_positions_by_magic(self, magic: int) -> tuple:
        ok, _ = self.ensure_connected()
        if not ok:
            return False, "MT5 ulanmagan"
        positions = self.get_positions_by_magic(magic)
        if not positions:
            return True, f"Magic #{magic} bo'yicha ochiq bitimlar yo'q."
        closed = 0
        errs = []
        for pos in positions:
            ok, msg = self.close_position(pos["ticket"])
            if ok:
                closed += 1
            else:
                errs.append(msg)
        if errs:
            return False, f"{closed} ta yopildi, xatolar: {'; '.join(errs[:2])}"
        return True, f"✅ Magic #{magic} bo'yicha {closed} ta bitim yopildi."

    @_synchronized
    def get_deals_summary_by_magic(self, magic: int, days: int = 7) -> dict:
        ok, _ = self.ensure_connected()  # (bool, str) tuple: `not tuple` har doim False edi
        if not ok:
            return {"connected": False, "trades": 0, "wins": 0, "profit": 0.0}
        now = datetime.now(timezone.utc)
        frm = now - timedelta(days=days)
        deals = mt5.history_deals_get(frm, history_window_end(now)) or []
        trades = 0
        wins = 0
        profit = 0.0
        for d in deals:
            if int(getattr(d, "magic", 0)) == int(magic) and getattr(d, "entry", 0) == 1:
                trades += 1
                p_val = float(getattr(d, "profit", 0.0)) + float(getattr(d, "commission", 0.0)) + float(getattr(d, "swap", 0.0))
                profit += p_val
                if p_val > 0:
                    wins += 1
        return {"connected": True, "trades": trades, "wins": wins, "profit": round(profit, 2)}

    @_synchronized
    def get_closed_positions(self, days: int = 4) -> Optional[list]:
        """So'nggi `days` kunda TO'LIQ yopilgan pozitsiyalar (signal_reconcile.ClosedPosition).

        Qo'lda ochilgan/yopilgan va SL qo'lda o'zgartirilgan bitimlar ham kiradi — signal
        natijasini asl SL/TP emas, haqiqiy MT5 natijasi bo'yicha yopish uchun.
        MT5 ulanmagan bo'lsa None qaytadi. Vaqtlar — broker server vaqti (qarang:
        get_server_utc_offset).
        """
        ok, _ = self.ensure_connected()
        if not ok:
            return None
        now = datetime.now(timezone.utc)
        # date_to kelajakka uzaytiriladi: deal vaqti broker SERVER soatida (UTC dan oldinda),
        # `date_to=now` bilan oxirgi ~2 soatdagi yopilishlar oynadan tashqarida qolardi.
        deals = mt5.history_deals_get(
            now - timedelta(days=int(days)), history_window_end(now)) or []
        open_ids = {int(p.ticket) for p in (mt5.positions_get() or [])}
        return signal_reconcile.build_closed_positions(deals, open_position_ids=open_ids)

    @_synchronized
    def get_server_utc_offset(self, symbol: str) -> Optional[int]:
        """Broker server vaqtining UTC dan farqi (soniya) yoki None (aniqlab bo'lmadi).

        Yangi tick vaqti bo'yicha taxmin qilinadi; bozor yopiq (tick eski) bo'lsa None.
        """
        import time as _time

        ok, _ = self.ensure_connected()
        if not ok:
            return None
        mt5_sym = self.resolve_symbol(symbol)
        tick = mt5.symbol_info_tick(mt5_sym) if mt5_sym else None
        if tick is None or not getattr(tick, "time", 0):
            return None
        return signal_reconcile.estimate_server_offset(float(tick.time), _time.time())


    # ═══════════════════════════════════════════════════════════════
    # KO'P HISOBLI (MULTI-ACCOUNT) BOSHQARUV VA PRO ANALITIKA
    # ═══════════════════════════════════════════════════════════════
    def list_accounts(self) -> List[Dict]:
        rows = self.db._execute_query(
            """
            SELECT id, label, login, password, server, terminal_path, is_active, auto_copy, created_at
            FROM mt5_accounts
            ORDER BY is_active DESC, id ASC
            """,
            (),
            is_fetch=True,
        ) or []
        return [
            {
                "id": int(r[0]),
                "label": r[1] or f"{r[2]} ({r[4]})",
                "login": int(r[2]),
                "password": r[3],
                "server": r[4],
                "terminal_path": r[5] or "",
                "is_active": int(r[6] or 0),
                "auto_copy": int(r[7] if r[7] is not None else 1),
                "created_at": r[8],
            }
            for r in rows
        ]

    def get_account_record(self, acc_id: int) -> Optional[Dict]:
        rows = self.db._execute_query(
            """
            SELECT id, label, login, password, server, terminal_path, is_active, auto_copy, created_at
            FROM mt5_accounts WHERE id = ?
            """,
            (int(acc_id),),
            is_fetch=True,
        ) or []
        if not rows:
            return None
        r = rows[0]
        return {
            "id": int(r[0]),
            "label": r[1] or f"{r[2]} ({r[4]})",
            "login": int(r[2]),
            "password": r[3],
            "server": r[4],
            "terminal_path": r[5] or "",
            "is_active": int(r[6] or 0),
            "auto_copy": int(r[7] if r[7] is not None else 1),
            "created_at": r[8],
        }

    def get_active_account_record(self) -> Optional[Dict]:
        accs = self.list_accounts()
        for a in accs:
            if a["is_active"]:
                return a
        return accs[0] if accs else None

    def add_or_update_account(
        self,
        login: int,
        password: str,
        server: str,
        terminal_path: str = "",
        label: str = "",
        set_active: bool = True,
        auto_copy: bool = True,
    ) -> int:
        t_path = (terminal_path or "").strip().strip('"').strip("'")
        lbl = (label or "").strip() or f"{login} ({server})"
        existing = self.db._execute_query(
            "SELECT id FROM mt5_accounts WHERE login = ? AND server = ?",
            (int(login), server.strip()),
            is_fetch=True,
        )
        if existing:
            acc_id = int(existing[0][0])
            self.db._execute_query(
                "UPDATE mt5_accounts SET password = ?, label = ?, terminal_path = CASE WHEN ? != '' THEN ? ELSE terminal_path END WHERE id = ?",
                (password, lbl, t_path, t_path, acc_id),
            )
        else:
            self.db._execute_query(
                """
                INSERT INTO mt5_accounts (label, login, password, server, terminal_path, is_active, auto_copy)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (lbl, int(login), password, server.strip(), t_path, 1 if set_active else 0, 1 if auto_copy else 0),
            )
            row = self.db._execute_query(
                "SELECT id FROM mt5_accounts WHERE login = ? AND server = ?",
                (int(login), server.strip()),
                is_fetch=True,
            )
            acc_id = int(row[0][0]) if row else 0

        if set_active and acc_id:
            self.db._execute_query("UPDATE mt5_accounts SET is_active = 0 WHERE id != ?", (acc_id,))
            self.db._execute_query("UPDATE mt5_accounts SET is_active = 1 WHERE id = ?", (acc_id,))
            self.db.set_setting("mt5_login", str(login))
            self.db.set_setting("mt5_password", password)
            self.db.set_setting("mt5_server", server.strip())
            self.db.set_setting("mt5_enabled", "1")
        return acc_id

    def delete_account(self, acc_id: int) -> Tuple[bool, str]:
        rec = self.get_account_record(acc_id)
        if not rec:
            return False, "Hisob topilmadi."
        was_active = bool(rec["is_active"])
        self.db._execute_query("DELETE FROM mt5_accounts WHERE id = ?", (int(acc_id),))
        if was_active:
            rem = self.list_accounts()
            if rem:
                nxt = rem[0]
                self.db._execute_query("UPDATE mt5_accounts SET is_active = 1 WHERE id = ?", (nxt["id"],))
                self.db.set_setting("mt5_login", str(nxt["login"]))
                self.db.set_setting("mt5_password", nxt["password"])
                self.db.set_setting("mt5_server", nxt["server"])
            else:
                self.db.set_setting("mt5_login", "")
                self.db.set_setting("mt5_password", "")
                self.db.set_setting("mt5_server", "")
                self.db.set_setting("mt5_enabled", "0")
        return True, f"🗑 Hisob o'chirildi: <b>{rec['login']}</b> ({rec['server']})"

    def toggle_auto_copy(self, acc_id: int) -> Tuple[bool, int]:
        rec = self.get_account_record(acc_id)
        if not rec:
            return False, 0
        new_val = 0 if rec["auto_copy"] else 1
        self.db._execute_query("UPDATE mt5_accounts SET auto_copy = ? WHERE id = ?", (new_val, int(acc_id)))
        return True, new_val

    def set_terminal_path(self, acc_id: int, path: str) -> Tuple[bool, str]:
        rec = self.get_account_record(acc_id)
        if not rec:
            return False, "Hisob topilmadi."
        clean_p = (path or "").strip().strip('"').strip("'")
        self.db._execute_query("UPDATE mt5_accounts SET terminal_path = ? WHERE id = ?", (clean_p, int(acc_id)))
        return True, f"✅ Terminal yo'li yangilandi: <code>{clean_p or 'Standart (Avto)'}</code>"

    @_synchronized
    def connect_account(self, acc_id: int, set_active: bool = True) -> Tuple[bool, str]:
        rec = self.get_account_record(acc_id)
        if not rec:
            return False, "Hisob topilmadi."
        return self.connect(
            rec["login"],
            rec["password"],
            rec["server"],
            save=set_active,
            terminal_path=rec.get("terminal_path", ""),
        )

    @_synchronized
    def restore_active_account(self) -> None:
        active = self.get_active_account_record()
        if not active or not MT5_AVAILABLE:
            return
        try:
            cur = mt5.account_info()
            if cur is not None and int(cur.login) == int(active["login"]):
                return
            self.connect(
                active["login"],
                active["password"],
                active["server"],
                save=False,
                terminal_path=active.get("terminal_path", ""),
            )
        except Exception:
            pass

    @_synchronized
    def get_account_analytics(self, acc_id: Optional[int] = None, days: int = 30, restore_active: bool = True) -> Dict:
        """Tanlangan hisob bo'yicha to'liq professional trader statistikasi, margin va ochiq bitimlarni qaytaradi."""
        rec = self.get_account_record(acc_id) if acc_id else self.get_active_account_record()
        if acc_id and not rec:
            return {"connected": False, "error": "Hisob topilmadi."}

        if rec:
            ok, msg = self.connect_account(rec["id"], set_active=False)
            if not ok:
                if restore_active:
                    self.restore_active_account()
                return {"connected": False, "error": msg, "account_record": rec}
        else:
            ok, msg = self.ensure_connected()
            if not ok:
                return {"connected": False, "error": msg, "account_record": None}

        try:
            info = mt5.account_info()
            if info is None:
                return {"connected": False, "error": "MT5 hisob ma'lumoti olinmadi.", "account_record": rec}

            trade_mode_map = {0: "DEMO", 1: "CONTEST", 2: "REAL"}
            trade_mode = trade_mode_map.get(int(getattr(info, "trade_mode", 0)), "REAL")
            balance = float(info.balance)
            equity = float(info.equity)
            margin = float(info.margin)
            free_margin = float(info.margin_free)
            margin_level = float(getattr(info, "margin_level", 0.0) or 0.0)
            floating_pnl = float(info.profit)
            floating_pct = (floating_pnl / balance * 100.0) if balance > 0 else 0.0

            positions = []
            for p in (mt5.positions_get() or []):
                positions.append({
                    "ticket": int(p.ticket),
                    "symbol": p.symbol,
                    "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                    "volume": float(p.volume),
                    "price_open": float(p.price_open),
                    "price_current": float(p.price_current),
                    "sl": float(p.sl),
                    "tp": float(p.tp),
                    "swap": float(getattr(p, "swap", 0.0)),
                    "profit": float(p.profit),
                    "magic": int(getattr(p, "magic", 0)),
                    "comment": getattr(p, "comment", ""),
                })

            from datetime import timedelta

            now_utc = datetime.now(timezone.utc)
            frm_utc = now_utc - timedelta(days=int(days))
            today_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
            week_start = now_utc - timedelta(days=7)

            deals = mt5.history_deals_get(frm_utc, history_window_end(now_utc)) or []

            # Bitimlar pozitsiya bo'yicha (qisman yopish = 1 bitim); depozit/yechish kirmaydi
            open_ids = {p["ticket"] for p in positions}
            st = mt5_stats.compute_stats(
                mt5_stats.closed_trades(deals, open_position_ids=open_ids)
            )
            today_pnl = mt5_stats.realized_pnl(deals, since=today_start.timestamp())
            week_pnl = mt5_stats.realized_pnl(deals, since=week_start.timestamp())

            trades, wins, losses = st["trades"], st["wins"], st["losses"]
            win_rate = st["win_rate"]
            gross_profit, gross_loss = st["gross_profit"], st["gross_loss"]
            net_profit = st["net_profit"]
            profit_factor = st["profit_factor"]
            avg_win, avg_loss, rr_ratio = st["avg_win"], st["avg_loss"], st["rr_ratio"]
            best_trade, worst_trade = st["best_trade"], st["worst_trade"]
            max_win_streak = st["max_win_streak"]
            max_loss_streak = st["max_loss_streak"]

            # Max DD: balans egri chizig'i (cho'qqiga nisbatan %), suzuvchi zarar bilan
            events = mt5_stats.balance_events(deals)
            max_dd_usd, max_dd_pct = mt5_stats.max_drawdown(
                events,
                mt5_stats.window_start_balance(balance, events),
                final_equity=equity,
            )
            daily_total, _base, daily_dd_pct = mt5_stats.daily_pnl_pct(
                balance, today_pnl, floating_pnl
            )
            daily_limit_pct = float(self.db.get_setting("mt5_daily_dd_pct", "3.0"))

            return {
                "connected": True,
                "account_record": rec,
                "info": {
                    "login": int(info.login),
                    "server": info.server,
                    "name": getattr(info, "name", ""),
                    "company": getattr(info, "company", ""),
                    "currency": getattr(info, "currency", "USD"),
                    "leverage": int(getattr(info, "leverage", 0)),
                    "trade_mode": trade_mode,
                    "balance": balance,
                    "equity": equity,
                    "margin": margin,
                    "free_margin": free_margin,
                    "margin_level": margin_level,
                    "profit": floating_pnl,
                    "floating_pct": floating_pct,
                },
                "daily_pnl": round(daily_total, 2),
                "daily_dd_pct": round(daily_dd_pct, 2),
                "daily_limit_pct": daily_limit_pct,
                "positions": positions,
                "stats_30d": {
                    "days": int(days),
                    "trades": trades,
                    "wins": wins,
                    "losses": losses,
                    "win_rate": round(win_rate, 1),
                    "net_profit": round(net_profit, 2),
                    "gross_profit": round(gross_profit, 2),
                    "gross_loss": round(gross_loss, 2),
                    "profit_factor": round(profit_factor, 2),
                    "avg_win": round(avg_win, 2),
                    "avg_loss": round(avg_loss, 2),
                    "rr_ratio": round(rr_ratio, 2),
                    "best_trade": round(best_trade, 2),
                    "worst_trade": round(worst_trade, 2),
                    "max_win_streak": max_win_streak,
                    "max_loss_streak": max_loss_streak,
                    "max_dd_usd": round(max_dd_usd, 2),
                    "max_dd_pct": round(max_dd_pct, 2),
                    "today_pnl": round(today_pnl, 2),
                    "week_pnl": round(week_pnl, 2),
                },
            }
        finally:
            if restore_active:
                self.restore_active_account()

    @_synchronized
    def get_all_accounts_summary(self) -> Dict:
        """Barcha saqlangan hisoblar bo'yicha umumiy balans, equity, P&L va bitimlar sonini yig'adi."""
        accs = self.list_accounts()
        items = []
        tot_bal = 0.0
        tot_eq = 0.0
        tot_pnl = 0.0
        tot_pos = 0
        for rec in accs:
            data = self.get_account_analytics(rec["id"], days=7, restore_active=False)
            if data.get("connected"):
                inf = data["info"]
                pos_cnt = len(data.get("positions", []))
                tot_bal += inf["balance"]
                tot_eq += inf["equity"]
                tot_pnl += inf["profit"]
                tot_pos += pos_cnt
                items.append({
                    "record": rec,
                    "connected": True,
                    "balance": inf["balance"],
                    "equity": inf["equity"],
                    "profit": inf["profit"],
                    "positions_count": pos_cnt,
                    "trade_mode": inf["trade_mode"],
                })
            else:
                items.append({
                    "record": rec,
                    "connected": False,
                    "error": data.get("error", "Ulanmadi"),
                })
        self.restore_active_account()
        return {
            "accounts": items,
            "total_balance": round(tot_bal, 2),
            "total_equity": round(tot_eq, 2),
            "total_profit": round(tot_pnl, 2),
            "total_positions": tot_pos,
        }

    @_synchronized
    def duplicate_position_note(self, sym: str, direction: str) -> str:
        """Ulangan hisobda bir juftlik + bir yo'nalishda ochiq pozitsiya limitiga
        yetilgan bo'lsa, sababi (aks holda bo'sh qator).

        Limit: mt5_max_pos_per_symbol (standart 1, 0 = cheklovsiz). Boshqa magic
        (EA, qo'lda) pozitsiyalari ham hisoblanadi: ekspozitsiya shu hisobda yig'iladi.
        """
        try:
            limit = int(float(self.db.get_setting("mt5_max_pos_per_symbol", "1")))
        except (TypeError, ValueError):
            limit = 1
        if limit <= 0:
            return ""
        broker_sym = self.resolve_symbol(sym) or sym
        side = "BUY" if direction.lower() == "buy" else "SELL"
        same = [
            p for p in self.get_open_positions()
            if p["symbol"] == broker_sym and p["type"] == side
        ]
        if len(same) >= limit:
            return (
                f"{sym} {side} bo'yicha ochiq pozitsiya bor ({len(same)}/{limit}), "
                f"takroriy kirish bloklandi."
            )
        return ""

    @contextmanager
    def account_session(self, acc_id: int) -> Iterator[Tuple[bool, str]]:
        """Bitta hisobga vaqtincha o'tadi, ish tugagach faol hisobga qaytaradi.

        Qulf butun blok davomida ushlanadi: boshqa oqimlar orada MT5 ga tegmaydi.
        Foydalanish: ``with mt5.account_session(5) as (ok, msg): ...``
        """
        with self._lock:
            try:
                ok, msg = self.connect_account(acc_id, set_active=False)
                yield ok, msg
            finally:
                self.restore_active_account()

    def _open_checked(
        self, symbol, direction, lot, sl, tp, comment, risk_perc, check_duplicates
    ) -> Dict:
        """Ulangan hisobda (ixtiyoriy takroriy tekshiruvdan so'ng) savdo ochadi."""
        if check_duplicates:
            note = self.duplicate_position_note(symbol, direction)
            if note:
                return {"ok": False, "error": note}
        return self.open_trade(
            symbol, direction, lot, sl, tp, comment=comment, risk_perc=risk_perc
        )

    def _dollar_basis_active(self) -> bool:
        """`$-SL` yoki `$-TP` yoqilganmi (split legda butun hajm asos bo'ladi)."""
        try:
            return (
                float(self.db.get_setting("mt5_dollar_tp", "0") or 0) > 0
                or float(self.db.get_setting("mt5_dollar_sl", "0") or 0) > 0
            )
        except (TypeError, ValueError):
            return False

    def _split_on_current_account(
        self, symbol, direction, lot, sl, targets, comment, risk_perc, check_duplicates
    ) -> List[Dict]:
        """Ulangan hisobda signalni TP1/TP2/TP3 leglariga bo'lib ochadi.

        Oldindan tekshiriladi (hech narsa ochilmasdan, aniq sabab bilan): SL majburiy va
        narxning to'g'ri tomonida, narx TP1 dan o'tib ketmagan (eskirgan signal), SL/TP broker
        stops-level ichida emas. Yaroqsiz TP tashlanadi, hajm qolgan leglarga bo'linadi.
        Takroriy kirish tekshiruvi signal uchun BIR marta (har leg uchun emas).
        """
        if lot is None and not risk_perc:
            return [{"ok": False, "error": "Lot ham, risk foizi ham berilmagan."}]
        try:
            sl_val = float(sl)
            sl_ok = sl_val > 0 and math.isfinite(sl_val)
        except (TypeError, ValueError):
            sl_val, sl_ok = 0.0, False
        if not sl_ok:
            return [{"ok": False, "error": "Stop-Loss majburiy: SL siz savdo ochilmaydi (kitob qoidasi)."}]

        clean = []
        for label, price in targets:
            try:
                value = float(price)
            except (TypeError, ValueError):
                continue
            if value > 0 and math.isfinite(value):
                clean.append((label, value))
        if not clean:
            return [{"ok": False, "error": "TP darajalari berilmagan."}]

        ok, msg = self.ensure_connected()
        if not ok:
            return [{"ok": False, "error": msg}]
        if check_duplicates:
            note = self.duplicate_position_note(symbol, direction)
            if note:
                return [{"ok": False, "error": note}]

        mt5_sym = self.resolve_symbol(symbol)
        if not mt5_sym:
            return [{"ok": False, "error": f"MT5 da <code>{symbol}</code> instrumenti topilmadi."}]
        info = mt5.symbol_info(mt5_sym)
        tick = mt5.symbol_info_tick(mt5_sym)
        if info is None or tick is None:
            return [{"ok": False, "error": f"{mt5_sym} narxi olinmadi."}]

        is_buy = direction.lower() == "buy"
        price = float(tick.ask if is_buy else tick.bid)
        if (is_buy and sl_val >= price) or (not is_buy and sl_val <= price):
            return [{
                "ok": False,
                "error": f"Stop-Loss narxning noto'g'ri tomonida: SL {sl_val} | narx {price}. Savdo ochilmadi.",
            }]
        tp1_label, tp1_price = clean[0]
        if (is_buy and price >= tp1_price) or (not is_buy and price <= tp1_price):
            return [{
                "ok": False,
                "error": f"Signal eskirgan: narx {price} {tp1_label} ({tp1_price}) dan o'tib ketgan. Savdo ochilmadi.",
            }]

        point = float(getattr(info, "point", 0.0) or 0.0)
        stops_lvl = float(getattr(info, "trade_stops_level", 0) or 0.0)
        min_dist = stops_lvl * point * 1.05 if (stops_lvl > 0 and point > 0) else 0.0
        try:
            d_sl_on = float(self.db.get_setting("mt5_dollar_sl", "0") or 0) > 0
        except (TypeError, ValueError):
            d_sl_on = False
        if min_dist > 0 and not d_sl_on and abs(price - sl_val) < min_dist:
            return [{
                "ok": False,
                "error": f"Stop-Loss broker minimal masofasidan yaqin ({abs(price - sl_val):.5g} < {min_dist:.5g}). Savdo ochilmadi.",
            }]
        valid = [
            (label, value) for label, value in clean
            if (value > price if is_buy else value < price) and abs(value - price) >= min_dist
        ]
        for label, value in clean:
            if (label, value) not in valid:
                logger.warning(
                    "[MT5] %s %s: %s (%s) broker stops-level ichida/noto'g'ri tomonda, tashlandi.",
                    symbol, direction, label, value,
                )
        if not valid:
            return [{"ok": False, "error": "Hech bir TP broker masofasiga to'g'ri kelmadi. Savdo ochilmadi."}]

        step = float(info.volume_step) or 0.01
        vol_min = float(info.volume_min)
        vol_max = float(info.volume_max)
        if risk_perc:
            acc = mt5.account_info()
            equity = min(float(acc.balance), float(acc.equity)) if acc is not None else 0.0
            t_size, t_val = self._tick_params(info)
            total, why = lot_sizing.lot_for_risk(
                equity, float(risk_perc), abs(price - sl_val), t_size, t_val, vol_min, vol_max, step
            )
            if total is None:
                return [{"ok": False, "error": f"Lot hisoblanmadi: {why}"}]
        else:
            total = round(round(float(lot) / step) * step, self._step_decimals(step))
            total = max(vol_min, min(vol_max, total))

        legs = self.split_volume_for_targets(total, valid, vol_min, step)
        if not legs:
            return [{"ok": False, "error": f"Hajm ({total}) minimal lotdan ({vol_min}) kichik: bo'lib bo'lmaydi."}]

        extra = {"dollar_basis_vol": total} if self._dollar_basis_active() else {}
        results: List[Dict] = []
        for label, tp_price, leg_vol in legs:
            res = self.open_trade(
                symbol, direction, leg_vol, sl_val, tp_price,
                comment=f"{comment} {label}"[:31], **extra
            )
            if not res.get("ok") and not results:
                # Birinchi leg ochilmadi: sabab umumiy (limit, ulanish...), qolganlarini urinmaymiz.
                return [{**res, "tp_label": label, "tp": tp_price, "split_count": len(legs)}]
            res.setdefault("tp", tp_price)
            results.append({**res, "tp_label": label, "split_count": len(legs)})
        return results

    @_synchronized
    def open_trade_split_all_accounts(
        self,
        symbol: str,
        direction: str,
        lot: Optional[float],
        sl: float,
        targets: List[tuple],
        comment: str = "Titan Multi",
        risk_perc: Optional[float] = None,
        check_duplicates: bool = False,
    ) -> List[Dict]:
        """Auto-Copy yoqilgan barcha hisoblarda signalni TP1/TP2/TP3 leglariga bo'lib ochadi.

        `targets`: [("TP1", narx), ("TP2", narx), ("TP3", narx)]. Hajm HAR hisobning o'z
        kapitalidan hisoblanib, leglarga bo'linadi (`split_volume_for_targets`).
        Natija: har leg (yoki rad etilgan hisob) uchun lug'at: login, server, is_active, ok,
        tp_label, tp, split_count, ticket, volume, price yoki error.
        """
        accs = [a for a in self.list_accounts() if a.get("auto_copy")]
        if not accs:
            entry = {
                "login": self.db.get_setting("mt5_login", ""),
                "server": self.db.get_setting("mt5_server", ""),
                "is_active": True,
            }
            legs = self._split_on_current_account(
                symbol, direction, lot, sl, targets, comment, risk_perc, check_duplicates
            )
            return [{**entry, **res} for res in legs]

        results: List[Dict] = []
        try:
            for rec in accs:
                entry = {
                    "login": rec["login"],
                    "server": rec["server"],
                    "account_id": rec["id"],
                    "is_active": bool(rec["is_active"]),
                }
                try:
                    ok, msg = self.connect_account(rec["id"], set_active=False)
                    if not ok:
                        legs = [{"ok": False, "error": msg}]
                    else:
                        legs = self._split_on_current_account(
                            symbol, direction, lot, sl, targets, comment, risk_perc,
                            check_duplicates,
                        )
                except Exception as e:  # bitta hisob xatosi qolganlarini to'xtatmasin
                    logger.exception(
                        "open_trade_split_all_accounts: %s hisobda xato", rec["login"]
                    )
                    legs = [{"ok": False, "error": f"Kutilmagan xato: {e}"}]
                results.extend({**entry, **res} for res in legs)
        finally:
            self.restore_active_account()
        return results

    @_synchronized
    def open_trade_all_accounts(
        self,
        symbol: str,
        direction: str,
        lot: Optional[float],
        sl: float,
        tp: float,
        comment: str = "Titan Multi",
        risk_perc: Optional[float] = None,
        check_duplicates: bool = False,
    ) -> List[Dict]:
        """Auto-Copy yoqilgan barcha hisoblarda savdo ochadi (hisoblar KETMA-KET).

        risk_perc berilsa, HAR hisobga o'z kapitaliga mos lot hisoblanadi.
        Faqat lot berilsa, u hamma hisobga bir xil beriladi va kichik hisobda
        risk himoyasi (mt5_max_risk_pct) uni bloklashi mumkin.
        check_duplicates=True bo'lsa, takroriy kirish (mt5_max_pos_per_symbol)
        HAR hisobning o'z pozitsiyalari bo'yicha tekshiriladi.

        Natija: har hisob uchun lug'at (login, server, account_id, is_active, ok, ...).
        Bitta hisobdagi xato qolganlarini to'xtatmaydi; oxirida faol hisobga qaytiladi.
        """
        accs = [a for a in self.list_accounts() if a.get("auto_copy")]
        if not accs:
            res = self._open_checked(
                symbol, direction, lot, sl, tp, comment, risk_perc, check_duplicates
            )
            return [{
                "login": self.db.get_setting("mt5_login", ""),
                "server": self.db.get_setting("mt5_server", ""),
                "is_active": True,
                **res,
            }]

        results = []
        try:
            for rec in accs:
                entry = {
                    "login": rec["login"],
                    "server": rec["server"],
                    "account_id": rec["id"],
                    "is_active": bool(rec["is_active"]),
                }
                try:
                    ok, msg = self.connect_account(rec["id"], set_active=False)
                    if not ok:
                        res = {"ok": False, "error": msg}
                    else:
                        res = self._open_checked(
                            symbol, direction, lot, sl, tp, comment,
                            risk_perc, check_duplicates,
                        )
                except Exception as e:  # bitta hisob xatosi qolganlarini to'xtatmasin
                    logger.exception(
                        "open_trade_all_accounts: %s hisobda xato", rec["login"]
                    )
                    res = {"ok": False, "error": f"Kutilmagan xato: {e}"}
                results.append({**entry, **res})
        finally:
            self.restore_active_account()
        return results