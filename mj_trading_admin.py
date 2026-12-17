import os
import re
import json
import requests
from utils.admin_errors import explain_http_error
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox

import sys
import time
import socket
import subprocess

def normalize_bot_url(raw: str) -> str:
    u = raw.strip().lstrip("@")
    if not u:
        return "https://t.me/Madaminjon01"
    u = u.replace("https://t.me/@", "https://t.me/").replace("http://t.me/@", "https://t.me/")
    if u.startswith(("http://", "https://")):
        return u
    if u.startswith("t.me/"):
        return "https://" + u.replace("t.me/@", "t.me/")
    return f"https://t.me/{u}"

def _find_project_root():
    candidates = [
        os.getcwd(),
        os.path.dirname(os.path.abspath(__file__)),
        os.path.dirname(sys.executable),
    ]
    for base in list(candidates):
        candidates.append(os.path.abspath(os.path.join(base, "..")))
        candidates.append(os.path.abspath(os.path.join(base, "..", "..")))
    for c in candidates:
        if os.path.exists(os.path.join(c, "license_server.py")):
            return c
    return None

def ensure_local_license_server(server_url: str, force_restart: bool = False):
    if not ("127.0.0.1" in server_url or "localhost" in server_url):
        return
    is_up = False
    try:
        with socket.create_connection(("127.0.0.1", 8090), timeout=0.6):
            is_up = True
    except OSError:
        is_up = False
    if is_up and not force_restart:
        return
    root = _find_project_root()
    if not root:
        return
    if is_up and force_restart:
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'license_server\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                capture_output=True, timeout=5
            )
            time.sleep(0.6)
        except Exception:
            pass
    script_path = os.path.join(root, "license_server.py")
    py_venv = os.path.join(root, ".venv_311", "Scripts", "python.exe")
    py_exe = py_venv if os.path.exists(py_venv) else sys.executable
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen([py_exe, script_path], cwd=root, creationflags=flags)
        time.sleep(2.0)
    except Exception:
        pass

CFG_PATH = "mj_admin_config.json"
PLAN_DAYS = {
    "1 Oy (30 kun)": ("1 Oy", 30),
    "3 Oy (90 kun)": ("3 Oy", 90),
    "1 Yil (365 kun)": ("1 Yil", 365),
    "Umrbod (Lifetime)": ("Umrbod", 36500),
}


def normalize_server_url(raw: str) -> str:
    url = raw.strip().rstrip("/")
    if not url:
        return "http://127.0.0.1:8090"
    # Windows'da 0.0.0.0 mijoz sifatida ulana olmaydi (WinError 10049) -> 127.0.0.1 ga aylantiramiz
    url = re.sub(r"^(https?://)?0\.0\.0\.0(?=(:|/|$))", r"\g<1>127.0.0.1", url)
    if not url.startswith(("http://", "https://")):
        # IP yoki localhost bo'lsa http://, domen bo'lsa https://
        if re.match(r"^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?$", url, re.IGNORECASE):
            url = "http://" + url
        else:
            url = "https://" + url
    return url


class MJAdminApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MJ_TRADING — Masofaviy Admin Panel")
        self.geometry("920x690")
        self.configure(bg="#0F172A")
        self.cfg = self._load_cfg()
        self._build_ui()
        ensure_local_license_server(self.cfg.get('server_url', 'http://127.0.0.1:8090'))
        self.refresh_all()

    def _load_cfg(self):
        if os.path.exists(CFG_PATH):
            try:
                with open(CFG_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"server_url": "https://tadbiko.uz", "admin_secret": "MJ_ADMIN_2026_SECRET"}

    def _save_cfg(self):
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2)

    def _headers(self):
        return {"X-Admin-Secret": self.ent_secret.get().strip()}

    def _url(self, path: str) -> str:
        norm = normalize_server_url(self.ent_server.get())
        self.ent_server.delete(0, tk.END)
        self.ent_server.insert(0, norm)
        return norm + path

    def _build_ui(self):
        hdr = tk.Frame(self, bg="#1E293B", height=56)
        hdr.pack(fill="x")
        tk.Label(hdr, text="MJ_TRADING ADMIN PANEL", font=("Segoe UI", 15, "bold"), fg="#F59E0B", bg="#1E293B").pack(side="left", padx=16, pady=10)

        tk.Label(hdr, text="Server / Domen:", fg="#94A3B8", bg="#1E293B").pack(side="left", padx=(14, 4))
        self.ent_server = tk.Entry(hdr, width=26, bg="#0F172A", fg="white", relief="flat")
        self.ent_server.insert(0, normalize_server_url(self.cfg.get("server_url", "https://tadbiko.uz")))
        self.ent_server.pack(side="left", padx=4, ipady=3)

        tk.Label(hdr, text="Secret:", fg="#94A3B8", bg="#1E293B").pack(side="left", padx=(10, 4))
        self.ent_secret = tk.Entry(hdr, width=16, show="*", bg="#0F172A", fg="white", relief="flat")
        self.ent_secret.insert(0, self.cfg.get("admin_secret", "MJ_ADMIN_2026_SECRET"))
        self.ent_secret.pack(side="left", padx=4, ipady=3)
        tk.Button(hdr, text="🔄 Ulanish", command=self.refresh_all, bg="#10B981", fg="white", relief="flat", padx=10).pack(side="right", padx=14)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background="#0F172A", borderwidth=0)
        style.configure("TNotebook.Tab", background="#1E293B", foreground="#E2E8F0", padding=[14, 8])
        style.map("TNotebook.Tab", background=[("selected", "#F59E0B")], foreground=[("selected", "#0F172A")])

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=14, pady=10)

        tab_lic = tk.Frame(nb, bg="#0F172A")
        tab_pay = tk.Frame(nb, bg="#0F172A")
        tab_set = tk.Frame(nb, bg="#0F172A")
        nb.add(tab_lic, text="🔑 Kalitlar & Obunalar")
        nb.add(tab_pay, text="💳 To'lov Skrinshotlari")
        nb.add(tab_set, text="⚙️ Tarif, Karta, Domen & Telegram")

        # ── Tab 1: Kalitlar ──
        top = tk.Frame(tab_lic, bg="#1E293B")
        top.pack(fill="x", padx=10, pady=10)
        tk.Label(top, text="Mijoz:", fg="#CBD5E1", bg="#1E293B").pack(side="left", padx=(10, 4), pady=10)
        self.ent_owner = tk.Entry(top, width=18, bg="#0F172A", fg="white", relief="flat")
        self.ent_owner.pack(side="left", padx=4, ipady=4)

        tk.Label(top, text="Qurilma ID:", fg="#CBD5E1", bg="#1E293B").pack(side="left", padx=(10, 4))
        self.ent_mid = tk.Entry(top, width=16, bg="#0F172A", fg="white", relief="flat")
        self.ent_mid.pack(side="left", padx=4, ipady=4)

        tk.Label(top, text="Tarif:", fg="#CBD5E1", bg="#1E293B").pack(side="left", padx=(10, 4))
        self.plan_var = tk.StringVar(value="1 Oy (30 kun)")
        ttk.Combobox(top, textvariable=self.plan_var, values=list(PLAN_DAYS.keys()), width=18, state="readonly").pack(side="left", padx=4)

        tk.Button(top, text="➕ Kalit Yaratish", command=self.create_key, bg="#10B981", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=5).pack(side="right", padx=10)

        cols_l = ("key", "owner", "mid", "plan", "status", "expires")
        self.tree_lic = ttk.Treeview(tab_lic, columns=cols_l, show="headings", height=15)
        for c, h, w in zip(cols_l, ["Kalit", "Mijoz", "Qurilma ID", "Tarif", "Holat", "Tugash sanasi"], [140, 120, 130, 80, 90, 110]):
            self.tree_lic.heading(c, text=h)
            self.tree_lic.column(c, width=w)
        self.tree_lic.pack(fill="both", expand=True, padx=10, pady=6)

        act_l = tk.Frame(tab_lic, bg="#0F172A")
        act_l.pack(fill="x", padx=10, pady=8)
        tk.Button(act_l, text="✅ Faollashtirish", command=lambda: self.set_lic_status("ACTIVE"), bg="#10B981", fg="white", relief="flat", padx=12, pady=6).pack(side="left", padx=4)
        tk.Button(act_l, text="⛔ Bloklash", command=lambda: self.set_lic_status("BLOCKED"), bg="#F59E0B", fg="#0F172A", relief="flat", padx=12, pady=6).pack(side="left", padx=4)
        tk.Button(act_l, text="🗑 Bekor Qilish (O'chirish)", command=lambda: self.set_lic_status("REVOKED"), bg="#EF4444", fg="white", relief="flat", padx=12, pady=6).pack(side="left", padx=4)
        tk.Button(act_l, text="🧹 Ro'yxatni Tozalash", command=lambda: self.clear_list("licenses"), bg="#64748B", fg="white", relief="flat", padx=12, pady=6).pack(side="right", padx=4)

        # ── Tab 2: To'lovlar ──
        cols_p = ("id", "client", "mid", "plan", "status", "key")
        self.tree_pay = ttk.Treeview(tab_pay, columns=cols_p, show="headings", height=17)
        for c, h, w in zip(cols_p, ["ID", "Mijoz", "Qurilma ID", "Tarif", "Holat", "Berilgan Kalit"], [50, 140, 140, 80, 90, 150]):
            self.tree_pay.heading(c, text=h)
            self.tree_pay.column(c, width=w)
        self.tree_pay.pack(fill="both", expand=True, padx=10, pady=8)

        act_p = tk.Frame(tab_pay, bg="#0F172A")
        act_p.pack(fill="x", padx=10, pady=8)
        tk.Button(act_p, text="🖼 Skrinshotni Ko'rish", command=self.open_shot, bg="#3B82F6", fg="white", relief="flat", padx=12, pady=6).pack(side="left", padx=4)
        tk.Button(act_p, text="✅ Tasdiqlash & Kalit Berish", command=self.approve_payment, bg="#10B981", fg="white", relief="flat", padx=12, pady=6).pack(side="left", padx=4)
        tk.Button(act_p, text="❌ Rad Etish", command=self.reject_payment, bg="#EF4444", fg="white", relief="flat", padx=12, pady=6).pack(side="left", padx=4)
        tk.Button(act_p, text="🧹 Ro'yxatni Tozalash", command=lambda: self.clear_list("payments"), bg="#64748B", fg="white", relief="flat", padx=12, pady=6).pack(side="right", padx=4)

        # ── Tab 3: Tarif, Karta, Domen & Telegram ──
        self.set_entries = {}
        fields = [
            ("public_server_url", "Mijozlar ulanadigan Server / Domen (masalan: api.mjtrading.uz):"),
            ("price_1m", "1 Oylik obuna narxi ($):"),
            ("price_3m", "3 Oylik obuna narxi ($):"),
            ("price_1y", "1 Yillik obuna narxi ($):"),
            ("price_lifetime", "Umrbod (Lifetime) narxi ($):"),
            ("card_number", "To'lov karta raqami:"),
            ("card_owner", "Karta egasi (F.I.O):"),
            ("tg_bot_token", "Telegram Bot Token (bildirishnomalar uchun):"),
            ("admin_chat_id", "Admin Chat ID:"),
            ("admin_username", "Admin Telegram @username:"),
            ("admin_email", "Admin Email:"),
            ("bot_url", "Mijozga ko'rinadigan Obuna Bot havolasi (https://t.me/...):"),
        ]
        grid_f = tk.Frame(tab_set, bg="#0F172A")
        grid_f.pack(fill="both", expand=True, padx=20, pady=10)
        for idx, (k, label) in enumerate(fields):
            tk.Label(grid_f, text=label, fg="#CBD5E1", bg="#0F172A", font=("Segoe UI", 9, "bold")).grid(row=idx, column=0, sticky="w", pady=4)
            ent = tk.Entry(grid_f, width=42, bg="#1E293B", fg="white", insertbackground="white", relief="flat")
            ent.grid(row=idx, column=1, padx=12, pady=4, ipady=4)
            self.set_entries[k] = ent

        tk.Button(tab_set, text="💾 Barcha Sozlamalarni Serverga Saqlash", command=self.save_settings, bg="#10B981", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=16, pady=8).pack(pady=8)

    def create_key(self):
        plan_name, days = PLAN_DAYS[self.plan_var.get()]
        try:
            r = requests.post(
                self._url("/admin/licenses/create"),
                headers=self._headers(),
                json={
                    "owner_name": self.ent_owner.get().strip() or "Mijoz",
                    "machine_id": self.ent_mid.get().strip(),
                    "plan_name": plan_name,
                    "plan_days": days,
                },
                timeout=10,
            )
            if r.status_code != 200:
                messagebox.showerror("Xato", explain_http_error(r.status_code, r.text, r.url))
                return
            data = r.json()
            if data.get("ok"):
                self.refresh_all()
                messagebox.showinfo("Yaratildi", f"Kalit: {data['license_key']}\nMuddat: {data['expires_at']}")
            else:
                messagebox.showerror("Xato", str(data))
        except Exception as e:
            messagebox.showerror("Server xatosi", str(e))

    def set_lic_status(self, status: str):
        sel = self.tree_lic.selection()
        if not sel:
            return
        key = self.tree_lic.item(sel[0])["values"][0]
        try:
            r = requests.post(self._url("/admin/licenses/status"), headers=self._headers(), json={"license_key": key, "status": status}, timeout=10)
            if r.status_code != 200:
                messagebox.showerror("Xato", explain_http_error(r.status_code, r.text, r.url))
                return
            self.refresh_all()
        except Exception as e:
            messagebox.showerror("Xato", str(e))

    def open_shot(self):
        sel = self.tree_pay.selection()
        if not sel:
            return
        pid = self.tree_pay.item(sel[0])["values"][0]
        try:
            r = requests.get(self._url(f"/admin/payments/image/{pid}"), headers=self._headers(), timeout=15)
            if r.status_code == 200:
                tmp = os.path.join(tempfile.gettempdir(), f"mj_pay_{pid}.png")
                with open(tmp, "wb") as f:
                    f.write(r.content)
                os.startfile(tmp) if os.name == "nt" else messagebox.showinfo("Saqlandi", tmp)
            else:
                messagebox.showwarning("Xato", "Rasm topilmadi.")
        except Exception as e:
            messagebox.showerror("Xato", str(e))

    def approve_payment(self):
        sel = self.tree_pay.selection()
        if not sel:
            return
        pid = self.tree_pay.item(sel[0])["values"][0]
        try:
            r = requests.post(self._url("/admin/payments/approve"), headers=self._headers(), json={"payment_id": int(pid)}, timeout=10)
            data = r.json()
            self.refresh_all()
            messagebox.showinfo("Tasdiqlandi", f"Kalit berildi:\n{data.get('license_key')}")
        except Exception as e:
            messagebox.showerror("Xato", str(e))

    def reject_payment(self):
        sel = self.tree_pay.selection()
        if not sel:
            return
        pid = self.tree_pay.item(sel[0])["values"][0]
        try:
            requests.post(self._url("/admin/payments/reject"), headers=self._headers(), json={"payment_id": int(pid)}, timeout=10)
            self.refresh_all()
        except Exception as e:
            messagebox.showerror("Xato", str(e))

    def save_settings(self):
        payload = {k: ent.get().strip() for k, ent in self.set_entries.items()}
        ensure_local_license_server(self.ent_server.get(), force_restart=True)
        if payload.get("public_server_url"):
            payload["public_server_url"] = normalize_server_url(payload["public_server_url"])
        if payload.get("bot_url"):
            payload["bot_url"] = normalize_bot_url(payload["bot_url"])
            self.set_entries["bot_url"].delete(0, tk.END)
            self.set_entries["bot_url"].insert(0, payload["bot_url"])
        try:
            r = requests.post(self._url("/admin/settings"), headers=self._headers(), json={"settings": payload}, timeout=10)
            if r.status_code == 200:
                messagebox.showinfo("Saqlandi", "Barcha tarif, karta, domen va Telegram sozlamalari serverga saqlandi!")
            else:
                messagebox.showerror("Xato", explain_http_error(r.status_code, r.text, r.url))
        except Exception as e:
            messagebox.showerror("Xato", str(e))

    def clear_list(self, target: str):
        label = "litsenziyalar" if target == "licenses" else "to'lovlar"
        if not messagebox.askyesno("Tasdiqlash", f"Barcha {label} ro'yxatini o'chirmoqchimisiz?"):
            return
        try:
            requests.post(self._url(f"/admin/{target}/clear"), headers=self._headers(), timeout=10)
            self.refresh_all()
        except Exception as e:
            messagebox.showerror("Xato", str(e))

    def refresh_all(self):
        norm_srv = normalize_server_url(self.ent_server.get())
        if norm_srv != self.ent_server.get().strip():
            self.ent_server.delete(0, tk.END)
            self.ent_server.insert(0, norm_srv)
        self.cfg["server_url"] = norm_srv
        self.cfg["admin_secret"] = self.ent_secret.get().strip()
        self._save_cfg()
        ensure_local_license_server(self.cfg["server_url"])
        try:
            r_lic = requests.get(self._url("/admin/licenses"), headers=self._headers(), timeout=8)
            if r_lic.status_code != 200:
                messagebox.showerror("Server", explain_http_error(r_lic.status_code, r_lic.text, r_lic.url))
                return
            lics = r_lic.json().get("licenses", [])
            pays = requests.get(self._url("/admin/payments"), headers=self._headers(), timeout=8).json().get("payments", [])
            st = requests.get(self._url("/admin/settings"), headers=self._headers(), timeout=8).json()

            for i in self.tree_lic.get_children():
                self.tree_lic.delete(i)
            for row in lics:
                self.tree_lic.insert("", "end", values=(row[0], row[1], row[2], row[3], row[5], row[6]))

            for i in self.tree_pay.get_children():
                self.tree_pay.delete(i)
            for row in pays:
                self.tree_pay.insert("", "end", values=(row[0], row[1], row[2], row[3], row[5], row[6]))

            for k, ent in self.set_entries.items():
                ent.delete(0, tk.END)
                ent.insert(0, st.get(k, ""))
        except Exception:
            pass


if __name__ == "__main__":
    MJAdminApp().mainloop()