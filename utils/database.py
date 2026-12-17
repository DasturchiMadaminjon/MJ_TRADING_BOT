import sqlite3
import os
import logging
from datetime import datetime, timezone, timedelta

logger = logging.getLogger(__name__)

# MT5 kuzatuvdagi bitimlar: kalit (login, ticket). Ticket raqami har broker serverida alohida
# sanaladi, shuning uchun ikki hisobda bir xil ticket bo'lishi mumkin.
MT5_TRADES_DDL = '''
    CREATE TABLE IF NOT EXISTS mt5_trades (
        ticket INTEGER NOT NULL,
        login INTEGER NOT NULL DEFAULT 0,
        symbol TEXT,
        direction TEXT,
        entry REAL,
        sl REAL,
        tp1 REAL,
        tp2 REAL,
        initial_volume REAL,
        tp1_done INTEGER DEFAULT 0,
        no_partial INTEGER DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (login, ticket)
    )
'''


class DatabaseManager:
    def __init__(self, db_path=None):
        if not db_path:
            db_path = os.getenv("DB_PATH", "logs/bot_data.db")
        self.db_path = db_path
        self._init_db()

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path, timeout=30)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
        except Exception:
            pass
        return conn

    def _execute_query(self, query, params=(), is_fetch=False):
        import time
        max_retries = 5
        for attempt in range(max_retries):
            conn = None
            try:
                conn = self._get_conn()
                cursor = conn.cursor()
                cursor.execute(query, params)
                if is_fetch:
                    return cursor.fetchall()
                conn.commit()
                return True
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    time.sleep(0.05 * (attempt + 1))  # Exponential backoff
                    continue
                logger.error(f"Database Query Error (Locked/Operational): {e}")
                return None
            except Exception as e:
                logger.error(f"Database Query Error: {e}")
                return None
            finally:
                if conn is not None:
                    conn.close()  # xato bo'lganda ham ulanish yopiladi


    def _init_db(self):
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    time TEXT, symbol TEXT, side TEXT,
                    entry REAL, result TEXT, r_gain REAL,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS stats (
                    key TEXT PRIMARY KEY, value TEXT
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS chat_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT, role TEXT, content TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    time TEXT, symbol TEXT, direction TEXT,
                    entry REAL, sl REAL, tp1 REAL,
                    quality INTEGER, reason TEXT,
                    result TEXT DEFAULT 'PENDING',
                    sig_hash TEXT,
                    realized_pnl REAL DEFAULT 0.0,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            # Migratsiya: yetishmagan ustunlarni qo'shish
            for col_name, col_type in [
                ('sl',          'REAL'),
                ('tp1',         'REAL'),
                ('quality',     'INTEGER'),
                ('reason',      'TEXT'),
                ('result',      "TEXT DEFAULT 'PENDING'"),
                ('sig_hash',    'TEXT'),
                ('realized_pnl','REAL DEFAULT 0.0'),
                ('mt5_ticket',  'INTEGER'),
            ]:
                try:
                    cursor.execute(f"ALTER TABLE signals ADD COLUMN {col_name} {col_type}")
                except sqlite3.OperationalError as e:
                    if "duplicate column name" not in str(e).lower():
                        logger.warning(f"Migratsiya ({col_name}): {e}")

            # ── Foydalanuvchilar jadvali (User Management) ─────────────────
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id   TEXT PRIMARY KEY,
                    username  TEXT,
                    first_name TEXT,
                    last_name  TEXT,
                    status    TEXT DEFAULT 'PENDING',
                    role      TEXT DEFAULT 'USER',
                    plan_name TEXT DEFAULT '',
                    expires_at TEXT DEFAULT '',
                    joined_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    last_active DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            for col_name, col_type in [
                ('plan_name',  "TEXT DEFAULT ''"),
                ('expires_at', "TEXT DEFAULT ''"),
            ]:
                try:
                    cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
                except sqlite3.OperationalError as e:
                    if "duplicate column name" not in str(e).lower():
                        logger.warning(f"Users migratsiya ({col_name}): {e}")

            # ── Obuna To'lovlari (Subscription Payments) ──────────────────
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS subscription_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    username TEXT DEFAULT '',
                    first_name TEXT DEFAULT '',
                    plan_code TEXT NOT NULL,
                    plan_name TEXT NOT NULL,
                    plan_days INTEGER NOT NULL,
                    price TEXT DEFAULT '',
                    photo_file_id TEXT DEFAULT '',
                    status TEXT DEFAULT 'PENDING',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # ── MT5 Aktiv Savdolar (Auto-Breakeven & Partial Close) ────────
            cursor.execute(MT5_TRADES_DDL)
            self._migrate_mt5_trades_login(conn)
            self._migrate_mt5_trades_no_partial(conn)

            # ✅ SQLite INDEX — Migratsiyadan KEYIN (ustunlar tayyor bo'lganida)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sig_timestamp ON signals(timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sig_symbol    ON signals(symbol)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sig_hash      ON signals(sig_hash)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_hist_symbol   ON history(symbol)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_status  ON users(status)")

            conn.commit()
            logger.info("SQLite Baza ✅ Tayyor: " + self.db_path)
        except Exception as e:
            logger.error(f"Baza yaratishda xato: {e}")
        finally:
            conn.close()

    def _migrate_mt5_trades_login(self, conn) -> None:
        """Eski `mt5_trades` (yagona kalit: ticket, hisob ustuni yo'q) ni (login, ticket) kalitiga o'tkazadi.

        Eski qatorlar o'sha paytdagi faol hisobga (`mt5_login`) yoziladi: ular shu hisobda ochilgan.
        Faol hisob noma'lum bo'lsa login = 0 ("noma'lum": monitor uni ulangan hisobniki deb qaraydi).
        Hammasi bitta tranzaksiyada: xato bo'lsa eski jadval o'zgarishsiz qoladi.
        """
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(mt5_trades)")]
            if not cols or "login" in cols:
                return
            legacy_login = 0
            try:
                row = conn.execute("SELECT value FROM stats WHERE key = 'mt5_login'").fetchone()
                legacy_login = self._login_from(row[0]) if row else 0
            except sqlite3.Error:
                legacy_login = 0
            conn.commit()  # ochiq tranzaksiya qolmasin: DDL ni bitta BEGIN ichida bajaramiz
            conn.execute("BEGIN")
            conn.execute("ALTER TABLE mt5_trades RENAME TO mt5_trades_legacy")
            conn.execute(MT5_TRADES_DDL)
            conn.execute(
                "INSERT INTO mt5_trades (ticket, login, symbol, direction, entry, sl, tp1, tp2, "
                "initial_volume, tp1_done, created_at) "
                "SELECT ticket, ?, symbol, direction, entry, sl, tp1, tp2, initial_volume, "
                "tp1_done, created_at FROM mt5_trades_legacy",
                (legacy_login,),
            )
            conn.execute("DROP TABLE mt5_trades_legacy")
            conn.commit()
            logger.info("mt5_trades migratsiya: hisob raqami ustuni qo'shildi (login=%s)", legacy_login)
        except Exception as e:
            conn.rollback()
            logger.error("mt5_trades migratsiya xatosi (eski jadval o'zgarmadi): %s", e)

    def _migrate_mt5_trades_no_partial(self, conn) -> None:
        """Eski `mt5_trades` ga `no_partial` ustunini qo'shadi (TP-split leglari 50% yopilmaydi).

        Ustun yo'q bo'lsa qo'shiladi, eski qatorlar 0 (oddiy bitim, 50% yopiladi) bo'ladi.
        """
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(mt5_trades)")]
            if cols and "no_partial" not in cols:
                conn.execute("ALTER TABLE mt5_trades ADD COLUMN no_partial INTEGER DEFAULT 0")
                conn.commit()
                logger.info("mt5_trades migratsiya: no_partial ustuni qo'shildi")
        except Exception as e:
            conn.rollback()
            logger.error("mt5_trades no_partial migratsiya xatosi: %s", e)

    @staticmethod
    def _login_from(raw) -> int:
        """Hisob raqamini butun songa aylantiradi; noto'g'ri/bo'sh qiymat -> 0 (noma'lum)."""
        text = "" if raw is None else str(raw).strip()
        return int(text) if text.isascii() and text.isdigit() else 0

    def _trade_login(self, login=None) -> int:
        """Bitim yozuvi uchun hisob raqami: berilmasa faol hisob (`mt5_login` sozlamasi)."""
        raw = self.get_setting("mt5_login", "") if login is None else login
        return self._login_from(raw)

    # ── MT5 Aktiv Savdolar ─────────────────────────────────────────────────────
    def add_mt5_trade(self, ticket: int, symbol: str, direction: str, entry: float, sl: float, tp1: float, tp2: float, volume: float, login=None, no_partial: bool = False):
        """Kuzatuvga bitim qo'shadi. `login` berilmasa faol hisob raqami yoziladi.

        `no_partial=True`: TP-split leg. TP1 ga yetganda 50% yopilmaydi, faqat SL kirishga o'tadi.
        """
        query = (
            "INSERT OR REPLACE INTO mt5_trades "
            "(ticket, login, symbol, direction, entry, sl, tp1, tp2, initial_volume, tp1_done, no_partial) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)"
        )
        self._execute_query(query, (int(ticket), self._trade_login(login), symbol, direction, float(entry), float(sl), float(tp1), float(tp2), float(volume), 1 if no_partial else 0))

    def get_active_mt5_trades(self, login=None) -> list:
        """Kuzatuvdagi bitimlar. `login` berilsa: shu hisobniki + hisobi noma'lum (0) qatorlar."""
        sql = (
            "SELECT ticket, login, symbol, direction, entry, sl, tp1, tp2, initial_volume, tp1_done, "
            "no_partial FROM mt5_trades"
        )
        params: tuple = ()
        if login is not None:
            sql += " WHERE login = ? OR login = 0"
            params = (self._trade_login(login),)
        rows = self._execute_query(sql + " ORDER BY ticket, login", params, is_fetch=True) or []
        return [
            {
                "ticket": r[0], "login": r[1], "symbol": r[2], "direction": r[3],
                "entry": r[4], "sl": r[5], "tp1": r[6], "tp2": r[7],
                "initial_volume": r[8], "tp1_done": bool(r[9]), "no_partial": bool(r[10]),
            }
            for r in rows
        ]

    def mark_mt5_tp1_done(self, ticket: int, login=None):
        """TP1 bajarildi. `login` berilmasa shu ticket barcha hisoblarda belgilanadi (eski xatti-harakat)."""
        if login is None:
            self._execute_query("UPDATE mt5_trades SET tp1_done = 1 WHERE ticket = ?", (int(ticket),))
        else:
            self._execute_query(
                "UPDATE mt5_trades SET tp1_done = 1 WHERE ticket = ? AND login = ?",
                (int(ticket), self._trade_login(login)),
            )

    def delete_mt5_trade(self, ticket: int, login=None):
        """Kuzatuvdan o'chiradi. `login` berilmasa shu ticket barcha hisoblardan o'chadi (eski xatti-harakat)."""
        if login is None:
            self._execute_query("DELETE FROM mt5_trades WHERE ticket = ?", (int(ticket),))
        else:
            self._execute_query(
                "DELETE FROM mt5_trades WHERE ticket = ? AND login = ?",
                (int(ticket), self._trade_login(login)),
            )

    # ── Signallar ──────────────────────────────────────────────────────────────
    def add_signal(self, time_str, symbol, direction, entry, sl, tp1, quality, reason, sig_hash=None):
        query = ("INSERT INTO signals "
                 "(time, symbol, direction, entry, sl, tp1, quality, reason, sig_hash) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)")
        self._execute_query(query, (time_str, symbol, direction.upper(), entry, sl, tp1, quality, reason, sig_hash))

    def get_pending_signals(self):
        query = "SELECT id, symbol, direction, entry, sl, tp1, timestamp FROM signals WHERE result = 'PENDING'"
        return self._execute_query(query, (), is_fetch=True)

    @staticmethod
    def _utc_epoch(*candidates) -> "float | None":
        """Birinchi o'qiladigan UTC vaqt satri -> epoch (soniya). DB vaqtlari UTC da."""
        for raw in candidates:
            if not raw:
                continue
            for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
                try:
                    return datetime.strptime(str(raw), fmt).replace(tzinfo=timezone.utc).timestamp()
                except ValueError:
                    continue
        return None

    def get_pending_signals_full(self) -> list:
        """PENDING signallar (dict): id, symbol, direction, entry, sl, tp1, ts (UTC epoch).

        MT5 natijasini bog'lash uchun (utils/signal_reconcile.py). `get_pending_signals`
        ning 7 elementli shakli o'zgarmagan.
        """
        rows = self._execute_query(
            "SELECT id, symbol, direction, entry, sl, tp1, timestamp, time "
            "FROM signals WHERE result = 'PENDING' ORDER BY id ASC",
            (), is_fetch=True) or []
        out = []
        for r in rows:
            ts = self._utc_epoch(r[6], r[7])
            if ts is None:
                continue
            out.append({'id': r[0], 'symbol': r[1], 'direction': r[2],
                        'entry': r[3], 'sl': r[4], 'tp1': r[5], 'ts': ts})
        return out

    def get_claimed_mt5_tickets(self) -> set:
        """Allaqachon signalga bog'langan MT5 pozitsiya ticketlari."""
        rows = self._execute_query(
            "SELECT mt5_ticket FROM signals WHERE mt5_ticket IS NOT NULL",
            (), is_fetch=True) or []
        return {int(r[0]) for r in rows}

    def finalize_signal_from_mt5(self, sig_id, result: str, r_value: float, ticket: int) -> bool:
        """PENDING signalni MT5 dagi HAQIQIY natija bilan yopadi (bir marta).

        Faqat hali PENDING bo'lsa yoziladi; tarixga (history) ham bir marta qo'shiladi.
        True — yangilandi, False — signal topilmadi yoki allaqachon yopilgan.
        """
        rows = self._execute_query(
            "SELECT symbol, direction, entry FROM signals WHERE id = ? AND result = 'PENDING'",
            (sig_id,), is_fetch=True)
        if not rows:
            return False
        sym, direction, entry = rows[0]
        ok = self._execute_query(
            "UPDATE signals SET result = ?, realized_pnl = ?, mt5_ticket = ? "
            "WHERE id = ? AND result = 'PENDING'",
            (result, float(r_value), int(ticket), sig_id))
        if not ok:
            return False
        self.add_history(
            datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M'),
            sym, str(direction).upper() == 'BUY', entry, result, float(r_value))
        return True

    # ── Natija nomlari va R qiymati ────────────────────────────────────────────
    @staticmethod
    def _result_class(result) -> str:
        """'WIN', 'WIN (TP1)', 'tp' ... -> 'WIN'; 'LOSS (SL)' -> 'LOSS'; 'SKIP'; 'OTHER'."""
        r = str(result or '').strip().upper()
        if r.startswith('WIN') or r.startswith('TP'):
            return 'WIN'
        if r.startswith('LOSS') or r.startswith('SL'):
            return 'LOSS'
        if r.startswith('SKIP'):
            return 'SKIP'
        return 'OTHER'

    @staticmethod
    def _r_multiple(entry, sl, tp1):
        """TP1 ga yetganda olinadigan R (foyda / risk). Ma'lumot yetmasa None."""
        try:
            risk = abs(float(entry) - float(sl))
            reward = abs(float(tp1) - float(entry))
        except (TypeError, ValueError):
            return None
        return round(reward / risk, 2) if risk > 0 else None

    def _result_r(self, result, entry, sl, tp1, legacy_win: float) -> float:
        cls = self._result_class(result)
        if cls == 'WIN':
            r = self._r_multiple(entry, sl, tp1)
            return r if r is not None else legacy_win
        if cls == 'LOSS':
            return -1.0
        return 0.0

    def update_signal_result(self, sig_id, result):
        rows = self._execute_query(
            "SELECT entry, sl, tp1 FROM signals WHERE id = ?", (sig_id,), is_fetch=True)
        pnl = 0.0
        if rows:
            entry, sl, tp1 = rows[0]
            pnl = self._result_r(result, entry, sl, tp1, legacy_win=1.5)
        query = "UPDATE signals SET result = ?, realized_pnl = ? WHERE id = ?"
        self._execute_query(query, (result, pnl, sig_id))

    def mark_signal_result(self, sig_hash: str, result: str) -> bool:
        """
        Sprint 2: TP/SL/Skip natijasini sig_hash orqali belgilash.
        result: 'tp' | 'sl' | 'skip'

        Faqat PENDING signal belgilanadi: ikkinchi bosish yoki monitor allaqachon
        natija bergan signal e'tiborsiz qoldiriladi (False qaytadi), tarixga ikki
        marta yozilmaydi. R qiymati signalning haqiqiy TP1/SL masofasidan olinadi.
        """
        result_map = {'tp': 'WIN', 'sl': 'LOSS', 'skip': 'SKIP'}
        db_result = result_map.get(result.lower(), result.upper())
        rows = self._execute_query(
            "SELECT id, symbol, direction, entry, sl, tp1 FROM signals "
            "WHERE sig_hash = ? AND result = 'PENDING' ORDER BY id DESC LIMIT 1",
            (sig_hash,), is_fetch=True)
        if not rows:
            return False
        sig_id, sym, direction, entry, sl, tp1 = rows[0]
        pnl = self._result_r(db_result, entry, sl, tp1, legacy_win=2.0)
        self._execute_query(
            "UPDATE signals SET result = ?, realized_pnl = ? WHERE id = ? AND result = 'PENDING'",
            (db_result, pnl, sig_id))
        self.add_history(
            datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M'),
            sym, direction == 'BUY', entry, db_result, pnl
        )
        return True

    # ── Sprint 2: Bugungi signallar ────────────────────────────────────────────
    def get_today_signals(self) -> list:
        """Bugungi UTC kun ichida yuborilgan barcha signallar."""
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        query = ("SELECT time, symbol, direction, entry, sl, tp1, quality, result "
                 "FROM signals WHERE time LIKE ? ORDER BY id DESC")
        rows = self._execute_query(query, (f"{today}%",), is_fetch=True)
        if not rows:
            return []
        return [{'time': r[0], 'symbol': r[1], 'direction': r[2],
                 'entry': r[3], 'sl': r[4], 'tp1': r[5],
                 'quality': r[6], 'result': r[7]} for r in rows]

    def delete_settings_by_prefix(self, prefix: str) -> int:
        """`prefix` bilan boshlanadigan sozlamalarni o'chiradi; o'chirilganlar sonini qaytaradi.

        Parametrlangan so'rov (substr bilan): prefiksdagi `_` va `%` belgilari maxsus emas.
        """
        if not prefix:
            return 0
        rows = self._execute_query(
            "SELECT COUNT(*) FROM stats WHERE substr(key, 1, ?) = ?",
            (len(prefix), prefix), is_fetch=True)
        count = int(rows[0][0]) if rows else 0
        if count:
            self._execute_query(
                "DELETE FROM stats WHERE substr(key, 1, ?) = ?", (len(prefix), prefix))
        return count

    # ── Savdo jurnali (kitob: barcha savdolarni yozib boring) ───────────────────
    def get_signal_journal(self, days: int = 30) -> list:
        """So'nggi `days` kundagi hamma signallar (eskidan yangiga), natijasi bilan."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%d %H:%M')
        query = ("SELECT id, time, symbol, direction, entry, sl, tp1, quality, reason, "
                 "result, realized_pnl FROM signals WHERE time >= ? ORDER BY id ASC")
        rows = self._execute_query(query, (cutoff,), is_fetch=True) or []
        keys = ('id', 'time', 'symbol', 'direction', 'entry', 'sl', 'tp1', 'quality',
                'reason', 'result', 'realized_pnl')
        return [dict(zip(keys, r)) for r in rows]

    # ── Sprint 2: Oylik va haftalik P&L ────────────────────────────────────────
    def get_period_pnl(self, days: int = 30) -> dict:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%d %H:%M')
        query = ("SELECT result, realized_pnl FROM signals "
                 "WHERE timestamp >= ? AND result != 'PENDING'")
        rows = self._execute_query(query, (cutoff,), is_fetch=True) or []

        tp = sl = skip = 0
        total_r = 0.0
        for row in rows:
            cls = self._result_class(row[0])
            pnl = float(row[1] or 0)
            if cls == 'WIN':   tp += 1
            elif cls == 'LOSS': sl += 1
            elif cls == 'SKIP': skip += 1
            total_r += pnl

        total = tp + sl
        winrate = round(tp / total * 100, 1) if total > 0 else 0.0
        return {
            'days': days, 'tp': tp, 'sl': sl, 'skip': skip,
            'total': total, 'winrate': winrate,
            'total_r': round(total_r, 2)
        }

    # ── Tarix ──────────────────────────────────────────────────────────────────
    def add_history(self, time_str, symbol, is_buy, entry, result, r_gain):
        side = 'BUY' if is_buy else 'SELL'
        query = "INSERT INTO history (time, symbol, side, entry, result, r_gain) VALUES (?, ?, ?, ?, ?, ?)"
        self._execute_query(query, (time_str, symbol, side, entry, result, r_gain))

    def get_history(self, limit=100):
        query = 'SELECT time, symbol, side, entry, result, r_gain FROM history ORDER BY id DESC LIMIT ?'
        rows = self._execute_query(query, (limit,), is_fetch=True)
        if not rows: return []
        return [{'time': r[0], 'symbol': r[1], 'buy': r[2] == 'BUY',
                 'entry': r[3], 'result': r[4], 'r': r[5]} for r in rows]

    # ── Chat tarixi ────────────────────────────────────────────────────────────
    def add_chat_message(self, user_id, role, content, max_history=15):
        uid_str = str(user_id)
        self._execute_query(
            "INSERT INTO chat_history (user_id, role, content) VALUES (?, ?, ?)",
            (uid_str, role, content))
        self._execute_query('''
            DELETE FROM chat_history
            WHERE id IN (
                SELECT id FROM chat_history
                WHERE user_id = ?
                ORDER BY id DESC LIMIT -1 OFFSET ?
            )''', (uid_str, max_history))

    def get_chat_history(self, user_id, limit=15):
        query = 'SELECT role, content FROM chat_history WHERE user_id = ? ORDER BY id ASC LIMIT ?'
        rows = self._execute_query(query, (str(user_id), limit), is_fetch=True)
        if not rows: return []
        return [{'role': r[0], 'content': r[1]} for r in rows]

    # ── Sozlamalar (Key-Value Store) ────────────────────────────────────────────
    def set_setting(self, key: str, value: str) -> None:
        self._execute_query(
            "INSERT OR REPLACE INTO stats (key, value) VALUES (?, ?)",
            (key, str(value))
        )

    def get_setting(self, key: str, default: str = "") -> str:
        rows = self._execute_query(
            "SELECT value FROM stats WHERE key = ?",
            (key,), is_fetch=True
        )
        if rows and rows[0]:
            return rows[0][0]
        return default

    # ── Foydalanuvchi Boshqaruvi ──────────────────────────────────────────────
    def register_or_update_user(
        self,
        user_id: str,
        username: str = None,
        first_name: str = None,
        last_name: str = None,
        default_status: str = "ACTIVE"
    ) -> None:
        uid = str(user_id)
        existing = self._execute_query(
            "SELECT status FROM users WHERE user_id = ?",
            (uid,), is_fetch=True
        )
        if existing:
            self._execute_query(
                "UPDATE users SET username=?, first_name=?, last_name=?, "
                "last_active=CURRENT_TIMESTAMP WHERE user_id=?",
                (username, first_name, last_name, uid)
            )
        else:
            self._execute_query(
                "INSERT INTO users (user_id, username, first_name, last_name, status) "
                "VALUES (?, ?, ?, ?, ?)",
                (uid, username, first_name, last_name, default_status)
            )

    def get_user_status(self, user_id: str):
        rows = self._execute_query(
            "SELECT status FROM users WHERE user_id = ?",
            (str(user_id),), is_fetch=True
        )
        if rows and rows[0]:
            return rows[0][0]
        return None

    def update_user_status(self, user_id: str, status: str) -> None:
        allowed = ('ACTIVE', 'BLOCKED', 'PENDING')
        if status not in allowed:
            logger.warning(f"update_user_status: Noto'g'ri status '{status}'. Ruxsat etilganlar: {allowed}")
            return
        self._execute_query(
            "UPDATE users SET status=? WHERE user_id=?",
            (status, str(user_id))
        )

    def get_all_users(self) -> list:
        rows = self._execute_query(
            "SELECT user_id, username, first_name, last_name, status, role, joined_at, last_active "
            "FROM users ORDER BY joined_at DESC",
            (), is_fetch=True
        ) or []
        return [
            {
                "user_id":    r[0],
                "username":   r[1] or "",
                "first_name": r[2] or "",
                "last_name":  r[3] or "",
                "status":     r[4] or "PENDING",
                "role":       r[5] or "USER",
                "joined_at":  r[6] or "",
                "last_active":r[7] or "",
            }
            for r in rows
        ]

    # ── Statistika ─────────────────────────────────────────────────────────────
    def get_stats(self, hours=None, limit=100):
        time_filter = ""
        params_hist = [limit]
        if hours:
            time_filter = " WHERE timestamp >= datetime('now', '-%d hours') " % hours
        query_hist = f"SELECT result, r_gain FROM history {time_filter} ORDER BY id DESC LIMIT ?"
        rows_hist = self._execute_query(query_hist, params_hist, is_fetch=True)
        query_sigs = f"SELECT COUNT(*) FROM signals {time_filter}"
        rows_sigs = self._execute_query(query_sigs, (), is_fetch=True)
        total_signals = rows_sigs[0][0] if rows_sigs else 0
        rows_pend = self._execute_query(
            "SELECT COUNT(*) FROM signals WHERE result = 'PENDING'", (), is_fetch=True)
        pending = rows_pend[0][0] if rows_pend else 0
        tp = sl = 0; total_r = 0.0
        if not rows_hist:
            return {"tp": 0, "sl": 0, "winrate": 0, "profit": 0.0,
                    "total": 0, "total_signals": total_signals, "pending": pending}
        for r in rows_hist:
            res = str(r[0]).upper()
            gain = float(r[1] or 0)
            if 'TP' in res or 'PROFIT' in res or 'WIN' in res: tp += 1
            elif 'SL' in res or 'LOSS' in res: sl += 1
            total_r += gain
        total = tp + sl
        winrate = round((tp / total * 100), 1) if total > 0 else 0
        return {"tp": tp, "sl": sl, "winrate": winrate,
                "profit": round(total_r, 2), "total": total,
                "total_signals": total_signals, "pending": pending}

    def clear_all_stats(self):
        self._execute_query("DELETE FROM signals")
        self._execute_query("DELETE FROM history")
        return True

    # ── Obuna va To'lov Boshqaruvi ─────────────────────────────────────────────
    def has_active_subscription(self, user_id: str) -> bool:
        rows = self._execute_query(
            "SELECT status, expires_at FROM users WHERE user_id = ?",
            (str(user_id),), is_fetch=True
        )
        if not rows or not rows[0]:
            return False
        status, expires_at = rows[0][0], (rows[0][1] or "").strip()
        if status != "ACTIVE":
            return False
        if not expires_at or expires_at == "LIFETIME":
            return True
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today > expires_at:
            self._execute_query(
                "UPDATE users SET status = 'PENDING' WHERE user_id = ?",
                (str(user_id),)
            )
            return False
        return True

    def activate_subscription(self, user_id: str, plan_name: str, plan_days: int) -> str:
        uid = str(user_id)
        if int(plan_days) <= 0:
            exp_str = "LIFETIME"
        else:
            base_dt = datetime.now(timezone.utc)
            rows = self._execute_query(
                "SELECT expires_at FROM users WHERE user_id = ?",
                (uid,), is_fetch=True
            )
            if rows and rows[0] and rows[0][0] and rows[0][0] != "LIFETIME":
                try:
                    cur_exp = datetime.strptime(rows[0][0], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                    if cur_exp > base_dt:
                        base_dt = cur_exp
                except ValueError:
                    pass
            exp_str = (base_dt + timedelta(days=int(plan_days))).strftime("%Y-%m-%d")
        self._execute_query(
            "UPDATE users SET status = 'ACTIVE', plan_name = ?, expires_at = ? WHERE user_id = ?",
            (plan_name, exp_str, uid)
        )
        return exp_str

    def create_sub_payment(
        self, user_id: str, username: str, first_name: str,
        plan_code: str, plan_name: str, plan_days: int, price: str, photo_file_id: str
    ) -> int:
        conn = self._get_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                '''INSERT INTO subscription_payments
                   (user_id, username, first_name, plan_code, plan_name, plan_days, price, photo_file_id, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING')''',
                (str(user_id), username or "", first_name or "", plan_code, plan_name, int(plan_days), price, photo_file_id)
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()

    def get_sub_payment(self, pay_id: int):
        rows = self._execute_query(
            "SELECT id, user_id, username, first_name, plan_code, plan_name, plan_days, price, photo_file_id, status "
            "FROM subscription_payments WHERE id = ?",
            (int(pay_id),), is_fetch=True
        )
        if not rows:
            return None
        r = rows[0]
        return {
            "id": int(r[0]), "user_id": str(r[1]), "username": r[2] or "",
            "first_name": r[3] or "", "plan_code": r[4], "plan_name": r[5],
            "plan_days": int(r[6]), "price": r[7] or "", "photo_file_id": r[8] or "",
            "status": r[9] or "PENDING",
        }

    def update_sub_payment_status(self, pay_id: int, status: str) -> None:
        self._execute_query(
            "UPDATE subscription_payments SET status = ? WHERE id = ?",
            (status, int(pay_id))
        )

    def delete_user(self, user_id: str) -> None:
        uid = str(user_id)
        self._execute_query("DELETE FROM subscription_payments WHERE user_id = ?", (uid,))
        self._execute_query("DELETE FROM users WHERE user_id = ?", (uid,))

    def delete_all_users(self, exclude_ids: list = None) -> int:
        excl = [str(x) for x in (exclude_ids or []) if str(x)]
        conn = self._get_conn()
        try:
            cur = conn.cursor()
            if excl:
                ph = ",".join("?" for _ in excl)
                cur.execute(f"DELETE FROM subscription_payments WHERE user_id NOT IN ({ph})", excl)
                cur.execute(f"DELETE FROM users WHERE user_id NOT IN ({ph})", excl)
            else:
                cur.execute("DELETE FROM subscription_payments")
                cur.execute("DELETE FROM users")
            deleted = cur.rowcount if cur.rowcount is not None else 0
            conn.commit()
            return int(deleted)
        finally:
            conn.close()