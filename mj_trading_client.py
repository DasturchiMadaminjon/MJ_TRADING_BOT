import os
import re
import uuid
import json
import hashlib
import requests
import subprocess
import sys
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from utils import launcher_path

CFG_PATH = "mj_client_config.json"
DEFAULT_SERVER_URL = "https://tadbiko.uz"


def normalize_server_url(raw: str) -> str:
    url = raw.strip().rstrip("/")
    if not url:
        return DEFAULT_SERVER_URL
    # Windows'da 0.0.0.0 mijoz sifatida ulana olmaydi (WinError 10049) -> 127.0.0.1 ga aylantiramiz
    url = re.sub(r"^(https?://)?0\.0\.0\.0(?=(:|/|$))", r"\g<1>127.0.0.1", url)
    if not url.startswith(("http://", "https://")):
        if re.match(r"^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?$", url, re.IGNORECASE):
            url = "http://" + url
        else:
            url = "https://" + url
    return url


def get_machine_id() -> str:
    raw = f"{uuid.getnode()}-{os.environ.get('COMPUTERNAME', 'PC')}"
    return "MJ-" + hashlib.sha256(raw.encode()).hexdigest()[:10].upper()


class MJTradingClientApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.machine_id = get_machine_id()
        self.cfg = self._load_cfg()
        self.remote_cfg = {
            "public_server_url": "",
            "price_1m": "15", "price_3m": "40", "price_1y": "120", "price_lifetime": "250",
            "card_number": "8600 0000 0000 0000", "card_owner": "MADAMINJON J.",
            "admin_username": "@Madaminjon01", "admin_email": "Madaminjonjorayev09@gmail.com",
            "bot_url": "https://t.me/awssignal_bot",
        }
        self.title("MJ_TRADING — Mijoz Ilovasi")
        self.geometry("720x670")
        self.configure(bg="#0F172A")
        self.resizable(False, False)
        self._build_ui()
        self.fetch_remote_config()
        self.refresh_license_status()

    def _load_cfg(self):
        if os.path.exists(CFG_PATH):
            try:
                with open(CFG_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "server_url": DEFAULT_SERVER_URL,
            "license_key": "", "tg_token": "", "tg_chat_id": "", "gemini_key": "", "claude_key": "", "client_name": ""
        }

    def _save_cfg(self):
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2, ensure_ascii=False)

    def _url(self, path: str) -> str:
        norm = normalize_server_url(self.ent_srv.get())
        if self.ent_srv.get().strip() != norm:
            self.ent_srv.delete(0, tk.END)
            self.ent_srv.insert(0, norm)
        return norm + path

    def _build_ui(self):
        hdr = tk.Frame(self, bg="#1E293B", height=64)
        hdr.pack(fill="x")
        tk.Label(hdr, text="MJ_TRADING", font=("Segoe UI", 18, "bold"), fg="#10B981", bg="#1E293B").pack(side="left", padx=20, pady=12)
        tk.Label(hdr, text=f"ID: {self.machine_id}", font=("Segoe UI", 9), fg="#94A3B8", bg="#1E293B").pack(side="left", padx=6)
        self.sub_lbl = tk.Label(hdr, text="Obuna: tekshirilmoqda...", font=("Segoe UI", 10, "bold"), fg="#F59E0B", bg="#1E293B")
        self.sub_lbl.pack(side="right", padx=20)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background="#0F172A", borderwidth=0)
        style.configure("TNotebook.Tab", background="#1E293B", foreground="#E2E8F0", padding=[14, 8])
        style.map("TNotebook.Tab", background=[("selected", "#10B981")], foreground=[("selected", "#0F172A")])

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=16, pady=12)

        tab_sub = tk.Frame(nb, bg="#0F172A")
        tab_keys = tk.Frame(nb, bg="#0F172A")
        tab_pay = tk.Frame(nb, bg="#0F172A")
        tab_help = tk.Frame(nb, bg="#0F172A")

        nb.add(tab_sub, text="🔑 Obuna & Bot")
        nb.add(tab_keys, text="🤖 Shaxsiy Kalitlar")
        nb.add(tab_pay, text="💳 To'lov & Tariflar")
        nb.add(tab_help, text="📞 Admin Aloqa")

        # ── Tab 1: Obuna & Bot ──
        self._label(tab_sub, "Server manzili / Domen (masalan: api.mjtrading.uz):", 14)
        self.ent_srv = self._entry(tab_sub, self.cfg.get("server_url", DEFAULT_SERVER_URL))
        self._label(tab_sub, "Litsenziya kaliti (MJ-XXXX-XXXX-XXXX):", 10)
        self.ent_key = self._entry(tab_sub, self.cfg.get("license_key", ""))

        row1 = tk.Frame(tab_sub, bg="#0F172A")
        row1.pack(fill="x", padx=20, pady=12)
        self._btn(row1, "✅ Obunani Yoqish", self.activate_license, "#10B981").pack(side="left", padx=(0, 10))
        self._btn(row1, "🤖 Obuna uchun Botga O'tish", self.open_bot_link, "#3B82F6").pack(side="left")

        tk.Frame(tab_sub, bg="#334155", height=1).pack(fill="x", padx=20, pady=16)
        self._btn(tab_sub, "🚀 Botni Ishga Tushirish (bot.bat)", self.launch_bot, "#F59E0B", fg="#0F172A").pack(padx=20, pady=8, anchor="w")

        # ── Tab 2: Shaxsiy TG Token & AI Kalitlar (Gemini + Claude) ──
        self._label(tab_keys, "Shaxsiy Telegram Bot Token:", 14)
        self.ent_tg = self._entry(tab_keys, self.cfg.get("tg_token", ""))
        self._label(tab_keys, "Shaxsiy Telegram Chat ID:", 8)
        self.ent_cid = self._entry(tab_keys, self.cfg.get("tg_chat_id", ""))
        self._label(tab_keys, "Gemini API Kaliti (bir nechta bo'lsa vergul bilan):", 8)
        self.ent_gemini = self._entry(tab_keys, self.cfg.get("gemini_key", self.cfg.get("ai_key", "")), show="*")
        self._label(tab_keys, "Claude (Anthropic) API Kaliti:", 8)
        self.ent_claude = self._entry(tab_keys, self.cfg.get("claude_key", ""), show="*")
        self._btn(tab_keys, "💾 Kalitlarni Saqlash (.env ga ham yoziladi)", self.save_api_keys, "#10B981").pack(padx=20, pady=16, anchor="w")

        # ── Tab 3: Tariflar va To'lov Skrinshoti ──
        self.card_info_lbl = tk.Label(tab_pay, text="", font=("Segoe UI", 10, "bold"), fg="#F59E0B", bg="#1E293B", justify="left", padx=14, pady=10)
        self.card_info_lbl.pack(fill="x", padx=20, pady=(14, 6))
        self._btn(tab_pay, "🔄 Tarif va Kartani Yangilash", self.fetch_remote_config, "#334155").pack(anchor="e", padx=20, pady=(0, 4))

        self._label(tab_pay, "Tarifni tanlang:", 4)
        self.plan_var = tk.StringVar(value="1 Oy")
        ttk.Combobox(tab_pay, textvariable=self.plan_var, values=["1 Oy", "3 Oy", "1 Yil", "Umrbod"], state="readonly", width=24).pack(anchor="w", padx=20)

        self._label(tab_pay, "Ismingiz / Telegram @username:", 8)
        self.ent_cname = self._entry(tab_pay, self.cfg.get("client_name", ""))
        self._label(tab_pay, "To'lov cheki (skrinshot):", 8)
        self.shot_var = tk.StringVar()
        self._entry(tab_pay, "", textvariable=self.shot_var)

        pay_row = tk.Frame(tab_pay, bg="#0F172A")
        pay_row.pack(fill="x", padx=20, pady=12)
        self._btn(pay_row, "📎 Skrinshot Tanlash", self.pick_screenshot, "#334155").pack(side="left", padx=(0, 10))
        self._btn(pay_row, "📤 Tasdiqlashga Yuborish", self.submit_payment, "#10B981").pack(side="left")

        # ── Tab 4: Admin Aloqa ──
        self._label(tab_help, "Admin bilan bog'lanish:", 24)
        self.btn_tg_adm = self._btn(tab_help, "💬 Telegram: @Madaminjon01", self.open_admin_tg, "#0EA5E9")
        self.btn_tg_adm.pack(padx=20, pady=10, anchor="w")
        self.btn_em_adm = self._btn(tab_help, "📧 Email: Madaminjonjorayev09@gmail.com", self.open_admin_email, "#F59E0B", fg="#0F172A")
        self.btn_em_adm.pack(padx=20, pady=10, anchor="w")

    def _label(self, parent, text, pady=8):
        lbl = tk.Label(parent, text=text, font=("Segoe UI", 10, "bold"), fg="#CBD5E1", bg="#0F172A")
        lbl.pack(anchor="w", padx=20, pady=(pady, 4))
        return lbl

    def _entry(self, parent, val="", show=None, textvariable=None):
        e = tk.Entry(parent, font=("Segoe UI", 10), bg="#1E293B", fg="#F8FAFC", insertbackground="white", relief="flat", show=show, textvariable=textvariable)
        if val and textvariable is None:
            e.insert(0, val)
        e.pack(fill="x", padx=20, ipady=7)
        return e

    def _btn(self, parent, text, cmd, bg, fg="#FFFFFF"):
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, font=("Segoe UI", 10, "bold"), relief="flat", padx=14, pady=8, cursor="hand2")

    def fetch_remote_config(self):
        try:
            r = requests.get(self._url("/api/config"), timeout=3)
        except Exception:
            # Agar asosiy domen ulanmasa, lokal 127.0.0.1:8090 ni tekshirib ko'ramiz
            try:
                r = requests.get("http://127.0.0.1:8090/api/config", timeout=2)
                if r.status_code == 200:
                    self.ent_srv.delete(0, tk.END)
                    self.ent_srv.insert(0, "http://127.0.0.1:8090")
                    self.cfg["server_url"] = "http://127.0.0.1:8090"
                    self._save_cfg()
            except Exception:
                r = None
        try:
            if r is None:
                raise RuntimeError("No server")
            if r.status_code == 200:
                self.remote_cfg = r.json()
                pub_url = self.remote_cfg.get("public_server_url", "").strip()
                if pub_url:
                    norm_pub = normalize_server_url(pub_url)
                    if norm_pub != normalize_server_url(self.ent_srv.get()):
                        try:
                            chk = requests.get(norm_pub + "/api/config", timeout=3)
                            if chk.status_code == 200:
                                self.ent_srv.delete(0, tk.END)
                                self.ent_srv.insert(0, norm_pub)
                                self.cfg["server_url"] = norm_pub
                                self._save_cfg()
                        except Exception:
                            pass
        except Exception:
            pass
        rc = self.remote_cfg
        self.card_info_lbl.config(
            text=(
                f"💳 Karta: {rc.get('card_number')} ({rc.get('card_owner')})\n"
                f"💰 Tariflar: 1 Oy: ${rc.get('price_1m')} | 3 Oy: ${rc.get('price_3m')} | "
                f"1 Yil: ${rc.get('price_1y')} | Umrbod: ${rc.get('price_lifetime')}"
            )
        )
        self.btn_tg_adm.config(text=f"💬 Telegram: {rc.get('admin_username')}")
        self.btn_em_adm.config(text=f"📧 Email: {rc.get('admin_email')}")

    def open_bot_link(self):
        self.fetch_remote_config()
        u = self.remote_cfg.get("bot_url", "https://t.me/Madaminjon01").strip()
        u = u.replace("https://t.me/@", "https://t.me/").replace("http://t.me/@", "https://t.me/")
        if not u.startswith(("http://", "https://")):
            u = "https://t.me/" + u.lstrip("@")
        sep = "&" if "?" in u else "?"
        webbrowser.open(f"{u}{sep}start={self.machine_id}")

    def open_admin_tg(self):
        self.fetch_remote_config()
        u = self.remote_cfg.get("admin_username", "@Madaminjon01").lstrip("@")
        webbrowser.open(f"https://t.me/{u}")

    def open_admin_email(self):
        self.fetch_remote_config()
        webbrowser.open(f"mailto:{self.remote_cfg.get('admin_email', 'Madaminjonjorayev09@gmail.com')}")

    def refresh_license_status(self):
        key = self.ent_key.get().strip()
        if not key:
            self.sub_lbl.config(text="Obuna: Faol emas 🔴", fg="#EF4444")
            return False
        try:
            r = requests.post(
                self._url("/api/verify"),
                json={"license_key": key, "machine_id": self.machine_id},
                timeout=8,
            )
            data = r.json()
            if data.get("valid"):
                self.sub_lbl.config(text=f"Obuna: FAOL 🟢 ({data.get('plan')} | {data.get('expires_at')})", fg="#10B981")
                return True
            self.sub_lbl.config(text=f"Obuna: {data.get('reason', 'Rad etildi')} 🔴", fg="#EF4444")
            return False
        except Exception:
            self.sub_lbl.config(text="Serverga ulanib bo'lmadi ⚠️", fg="#F59E0B")
            return False

    def activate_license(self):
        self.cfg["server_url"] = normalize_server_url(self.ent_srv.get())
        self.cfg["license_key"] = self.ent_key.get().strip()
        self._save_cfg()
        self.fetch_remote_config()
        if self.refresh_license_status():
            messagebox.showinfo("MJ_TRADING", "Obuna muvaffaqiyatli faollashtirildi!")
        else:
            messagebox.showwarning("MJ_TRADING", "Kalit yaroqsiz yoki serverga ulanib bo'lmadi.")

    def _sync_env(self, updates: dict):
        env_path = ".env"
        lines = []
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        kv = {}
        order = []
        for ln in lines:
            if "=" in ln and not ln.strip().startswith("#"):
                k, v = ln.split("=", 1)
                k = k.strip()
                kv[k] = v
                order.append(k)
        for k, v in updates.items():
            if v:
                if k not in kv:
                    order.append(k)
                kv[k] = v
        out = [f"{k}={kv[k]}" for k in order if k in kv]
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")

    def save_api_keys(self):
        self.cfg["tg_token"] = self.ent_tg.get().strip()
        self.cfg["tg_chat_id"] = self.ent_cid.get().strip()
        self.cfg["gemini_key"] = self.ent_gemini.get().strip()
        self.cfg["claude_key"] = self.ent_claude.get().strip()
        self._save_cfg()
        self._sync_env({
            "TELEGRAM_BOT_TOKEN": self.cfg["tg_token"],
            "TELEGRAM_CHAT_ID": self.cfg["tg_chat_id"],
            "GEMINI_API_KEY": self.cfg["gemini_key"],
            "ANTHROPIC_API_KEY": self.cfg["claude_key"],
        })
        messagebox.showinfo("MJ_TRADING", "Telegram, Gemini va Claude kalitlari saqlandi (.env ga ham yozildi)!")

    def pick_screenshot(self):
        path = filedialog.askopenfilename(filetypes=[("Rasmlar", "*.png *.jpg *.jpeg *.webp")])
        if path:
            self.shot_var.set(path)

    def submit_payment(self):
        cname = self.ent_cname.get().strip()
        src = self.shot_var.get().strip()
        if not cname or not src or not os.path.exists(src):
            messagebox.showerror("Xato", "Ism/@username va skrinshot faylini kiriting.")
            return
        self.cfg["client_name"] = cname
        self._save_cfg()
        try:
            with open(src, "rb") as f:
                r = requests.post(
                    self._url("/api/payment"),
                    data={"client_name": cname, "machine_id": self.machine_id, "plan_name": self.plan_var.get()},
                    files={"file": (os.path.basename(src), f)},
                    timeout=20,
                )
            if r.status_code == 200:
                messagebox.showinfo("Yuborildi", "To'lov skrinshoti adminga yuborildi! Tasdiqlashni kuting.")
            else:
                messagebox.showerror("Xato", r.text)
        except Exception as e:
            messagebox.showerror("Server xatosi", str(e))

    def launch_bot(self):
        if not self.refresh_license_status():
            messagebox.showwarning("Obuna", "Botni ishga tushirish uchun faol obuna kerak.")
            return
        app_dir = (
            os.path.dirname(sys.executable)
            if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.abspath(__file__))
        )
        dirs = launcher_path.search_dirs(app_dir, os.getcwd())
        path = launcher_path.find_launcher(dirs)
        if not path:
            messagebox.showerror("Xato", launcher_path.not_found_message(dirs))
            return
        try:
            # start "" <yo'l>: yo'lda bo'shliq bo'lsa ham to'g'ri ochiladi; bat o'z papkasidan ishlaydi
            subprocess.Popen(["cmd", "/c", "start", "", path], cwd=os.path.dirname(path))
        except OSError as e:
            messagebox.showerror("Xato", f"Botni ishga tushirib bo'lmadi: {e}")


if __name__ == "__main__":
    MJTradingClientApp().mainloop()