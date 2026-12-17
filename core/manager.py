import json
import logging
import hashlib
from datetime import datetime, timezone, timedelta
from utils.position_sizer import format_position_line
from utils.mt5_client import MT5Client

logger = logging.getLogger(__name__)


class TradeManager:
    """
    Sprint 1 + MT5 Integratsiyasi:
    ✅ #1 — Signal bilan birga chart rasm yuborish
    ✅ #2 — Duplicate signal deduplication (hash, 30 daqiqa)
    ✅ #4 — Loss streak >= 3 riskni avtomatik kamaytirish
    ✅ #6 — Signal xabariga ✅ TP / ❌ SL + ⚡ MT5 da Ochish inline tugmalari
    ✅ MT5 — Real balans/equity asosida lot, Avto-savdo, Daily DD & Spread filtri
    """

    def __init__(self, config, db, notifier):
        self.cfg = config
        self.notifier = notifier
        self.db = db
        self.mt5 = MT5Client(self.db)
        self.loss_streak = 0
        self._sent_signals: dict = {}
        self.DEDUP_WINDOW_MIN = 30

    # ─── Deduplication ────────────────────────────────────────────────────────
    def _signal_hash(self, sym: str, direction: str, entry: float) -> str:
        raw = f"{sym}:{direction}:{entry:.4f}"
        return hashlib.md5(raw.encode()).hexdigest()[:12]

    def _is_duplicate(self, sym: str, direction: str, entry: float) -> bool:
        h = self._signal_hash(sym, direction, entry)
        now = datetime.now(timezone.utc)
        if h in self._sent_signals:
            age = (now - self._sent_signals[h]).total_seconds() / 60
            if age < self.DEDUP_WINDOW_MIN:
                logger.info(f"[DEDUP] {sym} {direction} — {age:.1f} daqiqa oldin yuborilgan, skip.")
                return True
        self._sent_signals[h] = now
        cutoff = now - timedelta(minutes=self.DEDUP_WINDOW_MIN * 2)
        self._sent_signals = {k: v for k, v in self._sent_signals.items() if v > cutoff}
        return False

    # ─── Streak va Risk Himoyasi ───────────────────────────────────────────────
    def _get_effective_risk(self) -> float:
        base_risk = float(self.cfg.get('trend', {}).get('risk_perc', 2.0))
        if self.loss_streak >= 5:
            effective = base_risk / 4
            logger.warning(f"[STREAK] {self.loss_streak} ta zarar! Risk {effective:.1f}% ga tushirildi.")
            return effective
        elif self.loss_streak >= 3:
            effective = base_risk / 2
            logger.warning(f"[STREAK] {self.loss_streak} ta zarar! Risk {effective:.1f}% ga tushirildi.")
            return effective
        return base_risk

    # ─── Avto-savdo natijasi (hisob bo'yicha) ─────────────────────────────────
    def _handle_auto_results(self, results, sym, sig, target_tp) -> str:
        """Hisob bo'yicha natijalarni xabarga aylantiradi.

        Faqat FAOL hisob bitimlari Auto-BU/Partial kuzatuviga yoziladi: monitor
        faqat ulangan (faol) hisobning pozitsiyalarini ko'radi.
        """
        multi = len(results) > 1
        lines, untracked = [], False
        for res in results:
            tag = f" (hisob {res.get('login')})" if multi else ""
            if res.get("ok"):
                if res.get("is_active", True):
                    self.db.add_mt5_trade(
                        res["ticket"], sym, sig.direction,
                        res["price"], sig.sl, sig.tp1, target_tp, res["volume"]
                    )
                else:
                    untracked = True
                lines.append(
                    f"\n🤖 <b>AVTO-SAVDO OCHILDI{tag}:</b> #{res['ticket']} "
                    f"({res['volume']} Lot @ <code>{res['price']}</code>)"
                )
            else:
                lines.append(f"\n⚠️ <b>Avto-savdo ochilmadi{tag}:</b> {res.get('error')}")
        if untracked:
            lines.append("\nℹ️ Auto-BU/Partial faqat faol hisobdagi bitimlar uchun ishlaydi.")
        return "".join(lines)

    def _handle_split_results(self, results, sym, sig) -> str:
        """TP1/TP2/TP3 split natijalarini kuzatuvga yozadi va Telegram matnini qaytaradi."""
        logins = {r.get("login") for r in results}
        multi = len(logins) > 1
        lines, untracked = [], False
        for res in results:
            tag = f" (hisob {res.get('login')})" if multi else ""
            lbl = res.get("tp_label", "TP")
            if res.get("ok"):
                if res.get("is_active", True):
                    # TP1 leg o'zi TP1 da yopiladi. TP2/TP3 leglari esa TP1 da SL->BE bo'ladi (50% yopilmaydi).
                    if lbl != "TP1":
                        is_split = int(res.get("split_count", 1)) > 1
                        self.db.add_mt5_trade(
                            res["ticket"], sym, sig.direction,
                            res["price"], sig.sl, sig.tp1, float(res.get("tp") or sig.tp2 or sig.tp1),
                            res["volume"], login=res.get("login"), no_partial=is_split
                        )
                else:
                    untracked = True
                lines.append(
                    f"\n🤖 <b>AVTO {lbl}{tag}:</b> #{res['ticket']} "
                    f"({res['volume']} Lot @ <code>{res['price']}</code> → <code>{res.get('tp', 0):.5g}</code>)"
                )
            else:
                lines.append(f"\n⚠️ <b>Avto {lbl} ochilmadi{tag}:</b> {res.get('error')}")
        if untracked:
            lines.append("\nℹ️ Auto-BU/Partial faqat faol hisobdagi bitimlar uchun ishlaydi.")
        return "".join(lines)

    # ─── Asosiy Signal Yuborish ────────────────────────────────────────────────
    async def process_and_send_signal(self, sym, sig, state, ai_reason=None, chart_buf=None):
        if not sig:
            return

        logger.info(f"🚚 [MANAGER] Signal processing started for {sym} {sig.direction}")

        if self._is_duplicate(sym, sig.direction, sig.entry):
            return

        now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')
        sig_hash = self._signal_hash(sym, sig.direction, sig.entry)
        self.db.add_signal(
            now_str, sym, sig.direction, sig.entry, sig.sl, sig.tp1,
            int(sig.quality), sig.reason, sig_hash=sig_hash
        )

        # Real MT5 balans/equity yoki soxta balans
        acc = self.mt5.get_account_info()
        mt5_connected = acc.get("connected", False)
        if mt5_connected:
            balance = min(acc["balance"], acc["equity"])
            bal_tag = f"MT5 Real (${acc['balance']:,.2f} | Eq: ${acc['equity']:,.2f})"
        else:
            balance = state.get('terminal', {}).get('balance', 5000.0)
            bal_tag = f"Demo/Lokal (${balance:,.2f})"

        risk_pct = self._get_effective_risk()
        base_risk = float(self.cfg.get('trend', {}).get('risk_perc', 2.0))
        streak_warning = ""
        if self.loss_streak >= 3:
            streak_warning = (
                f"\n⚠️ <b>OGOHLANTIRISH:</b> {self.loss_streak} ta ketma-ket zarar!\n"
                f"Risk avtomatik {base_risk}% → <b>{risk_pct:.1f}%</b> ga tushirildi.\n"
            )

        direction_str = "🟢 BUY (LONG)" if sig.direction == 'buy' else "🔴 SELL (SHORT)"

        # Real MT5 lot hisoblash (agar ulangan bo'lsa)
        mt5_lot = self.mt5.calculate_lot(sym, sig.entry, sig.sl, risk_pct) if mt5_connected else None
        lot_note = ""
        if mt5_connected and mt5_lot is None:
            # Minimal lot ham riskka sig'masa: lot None, savdo ochilmaydi (sababi bilan)
            lot_note = self.mt5.calculate_lot_ex(sym, sig.entry, sig.sl, risk_pct)[1]
        pos_line = format_position_line(
            balance, risk_pct, sig.entry, sig.sl, sig.tp1, sig.tp2, sym
        )
        if mt5_lot is not None:
            pos_line += f"\n   ├ MT5 Real Lot: <b>{mt5_lot} Lot</b> ({bal_tag})"
        elif lot_note:
            pos_line += f"\n   ├ ⛔ <b>MT5 da savdo ochilmaydi:</b> {lot_note} ({bal_tag})"

        # 1-bosishda savdo ochish uchun signal parametrlarini saqlaymiz
        if not hasattr(self.notifier, "pending_trade_signals"):
            self.notifier.pending_trade_signals = {}
        self.notifier.pending_trade_signals[sig_hash] = {
            "symbol": sym,
            "direction": sig.direction,
            "entry": float(sig.entry),
            "sl": float(sig.sl),
            "tp1": float(sig.tp1),
            "tp2": float(sig.tp2),
            "tp3": float(sig.tp3) if getattr(sig, "tp3", None) else 0.0,
            "lot": float(mt5_lot) if mt5_lot is not None else 0.01,
            "risk_pct": risk_pct,
        }

        # Avto-savdo (ON bo'lsa va sifat >= chegara)
        auto_note = ""
        if mt5_connected and self.db.get_setting("mt5_auto_trade", "OFF") == "ON":
            default_q = str(self.cfg.get("smc", {}).get("min_quality", 75.0))
            min_q = float(self.db.get_setting("mt5_auto_quality", default_q))
            if float(sig.quality) >= min_q:
                split_on = self.db.get_setting("mt5_tp_split", "ON") == "ON"
                if split_on:
                    tp_targets = [("TP1", float(sig.tp1)), ("TP2", float(sig.tp2))]
                    if getattr(sig, "tp3", None) and float(sig.tp3) > 0:
                        tp_targets.append(("TP3", float(sig.tp3)))
                    results = self.mt5.open_trade_split_all_accounts(
                        sym, sig.direction, None, sig.sl, tp_targets,
                        comment="Titan Auto", risk_perc=risk_pct, check_duplicates=True
                    )
                    auto_note = self._handle_split_results(results, sym, sig)
                else:
                    target_tp = float(sig.tp2 or sig.tp1)
                    results = self.mt5.open_trade_all_accounts(
                        sym, sig.direction, None, sig.sl, target_tp,
                        comment="Titan Auto", risk_perc=risk_pct, check_duplicates=True
                    )
                    auto_note = self._handle_auto_results(results, sym, sig, target_tp)

        uzt = datetime.now(timezone.utc) + timedelta(hours=5)
        terminal_time = sig.timestamp.strftime('%H:%M') if hasattr(sig.timestamp, 'strftime') else str(sig.timestamp)

        if self.cfg.get('trend', {}).get('fibo_split_enabled', True):
            e2 = sig.entry - (sig.entry - sig.sl) * 0.382
            short_msg  = f"🚀 <b>YANGI SIGNAL: {sym}</b>\n"
            short_msg += f"━━━━━━━━━━━━━━━━━━━━\n"
            short_msg += f"🔔 Signal: <b>{direction_str}</b>\n"
            short_msg += f"💎 Sifat: <code>{sig.quality:.1f}%</code>\n"
            if streak_warning:
                short_msg += streak_warning
            short_msg += f"\n📥 1-Kirish: <code>{sig.entry:.5g}</code>\n"
            short_msg += f"📥 2-Kirish: <code>{e2:.5g}</code>\n"
            short_msg += f"🛡 Stop-Loss: <code>{sig.sl:.5g}</code>\n\n"
            short_msg += f"🎯 Maqsadlar:\n"
            short_msg += f"   1. TP1: <code>{sig.tp1:.5g}</code>\n"
            short_msg += f"   2. TP2: <code>{sig.tp2:.5g}</code>\n"
            short_msg += f"   3. TP3: <code>{sig.tp3:.5g}</code>\n\n"
            short_msg += f"🧠 <b>Asos:</b> {sig.reason}\n"
            short_msg += f"━━━━━━━━━━━━━━━━━━━━\n"
            short_msg += f"🕐 <b>UZT:</b> {uzt.strftime('%H:%M')} | 🏛 <b>Terminal:</b> {terminal_time}\n"
            short_msg += f"━━━━━━━━━━━━━━━━━━━━\n"
            short_msg += pos_line + "\n"
            if auto_note:
                short_msg += auto_note + "\n"
            short_msg += f"━━━━━━━━━━━━━━━━━━━━\n"
            short_msg += f"⚡ Titan V27.2 Master"

            ai_msg = f"🤖 <b>{sym} BO'YICHA AI XULOSASI:</b>\n\n{ai_reason}" if ai_reason else ""
        else:
            short_msg = f"🚀 Signal: {sym} @ {sig.entry}\nSL: {sig.sl}\n{pos_line}{auto_note}"
            ai_msg = f"🤖 <b>AI Xulosasi:</b>\n{ai_reason}" if ai_reason else ""

        lot_label = f"{mt5_lot} Lot" if mt5_lot is not None else "MT5"
        ikb = {'inline_keyboard': [
            [
                {'text': "✅ TP urdi", 'callback_data': f"sig_tp:{sig_hash}:{sym}"},
                {'text': "❌ SL urdi", 'callback_data': f"sig_sl:{sig_hash}:{sym}"},
                {'text': "⏭ O'tkazdim", 'callback_data': f"sig_skip:{sig_hash}:{sym}"}
            ],
            [
                {'text': "🎯 TP1", 'callback_data': f"mt5_open_tp:{sig_hash}:1"},
                {'text': "🎯 TP2", 'callback_data': f"mt5_open_tp:{sig_hash}:2"},
                {'text': "🎯 TP3", 'callback_data': f"mt5_open_tp:{sig_hash}:3"},
            ],
            [
                {'text': f"⚡ 3 ga bo'lib ochish ({lot_label})", 'callback_data': f"mt5_open_split:{sig_hash}"}
            ]
        ]}

        try:
            if chart_buf:
                await self.notifier.send_photo(
                    photo=chart_buf, caption=short_msg, kb=json.dumps(ikb)
                )
                logger.info(f"✅ [MANAGER] Signal {sym} sent with CHART photo.")
            else:
                await self.notifier.send(short_msg, kb=json.dumps(ikb))
                logger.info(f"✅ [MANAGER] Signal {sym} sent as TEXT (no chart).")

            if ai_msg:
                await self.notifier.send(ai_msg)
                logger.info(f"🤖 [MANAGER] AI Analysis for {sym} sent separately.")

            # ACTIVE oddiy foydalanuvchilarga ham signalni uzatish (MT5 admin tugmalarisiz)
            if hasattr(self.notifier, "get_active_user_ids"):
                extra_uids = self.notifier.get_active_user_ids()
                if extra_uids:
                    user_msg = short_msg
                    if auto_note and auto_note in user_msg:
                        user_msg = user_msg.replace(auto_note + "\n", "").replace(auto_note, "")
                    for u_cid in extra_uids:
                        try:
                            if chart_buf:
                                await self.notifier.send_photo(photo=chart_buf, caption=user_msg, cid=u_cid)
                            else:
                                await self.notifier.send(user_msg, cid=u_cid)
                            if ai_msg:
                                await self.notifier.send(ai_msg, cid=u_cid)
                        except Exception as ue:
                            logger.warning(f"User broadcast error ({u_cid}): {ue}")
        except Exception as e:
            logger.error(f"❌ [MANAGER] Failed to send {sym} to Telegram: {e}")

    def handle_loss(self):
        self.loss_streak += 1

    def handle_win(self):
        self.loss_streak = 0