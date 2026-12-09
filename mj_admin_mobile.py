"""
MJ_TRADING — Mobil Admin Panel (Android APK / Kivy)
Desktop mj_trading_admin.py ning to'liq mobil kloni:
- To'lov cheklarini ko'rish (rasm), Tasdiqlash va Rad etish (o'chirish)
- Litsenziyalarni ko'rish, Yangi kalit yaratish va Bekor qilish (o'chirish)
- Tariflar, Karta, Bot Token va Server sozlamalarini tahrirlash
"""
import os
import re
import json
import sys
import time
import socket
import tempfile
import subprocess
import threading
import requests

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.popup import Popup
from kivy.uix.spinner import Spinner

Window.clearcolor = (0.059, 0.090, 0.165, 1)  # #0F172A
if os.name == "nt":
    Window.size = (430, 760)
ADMIN_CFG_FILE = "mj_admin_mobile_cfg.json"

PLAN_DAYS = {
    "1 Oy": 30,
    "3 Oy": 90,
    "1 Yil": 365,
    "Umrbod": 36500,
}


def ensure_local_license_server(server_url: str, force_restart: bool = False):
    """Windows'da lokal license_server.py ni avtomatik ishga tushirish / qayta yuklash (Android'da o'tkazib yuboradi)."""
    if os.name != "nt" or not os.path.exists("license_server.py"):
        return
    if not ("127.0.0.1" in server_url or "localhost" in server_url):
        return
    if not force_restart:
        try:
            with socket.create_connection(("127.0.0.1", 8090), timeout=0.6):
                return
        except OSError:
            pass
    try:
        if force_restart:
            subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'license_server\\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
                ],
                creationflags=0x08000000, timeout=6
            )
            time.sleep(0.5)
        venv_py = os.path.join(".venv_311", "Scripts", "python.exe")
        py_exe = venv_py if os.path.exists(venv_py) else sys.executable
        subprocess.Popen(
            [py_exe, "license_server.py"],
            creationflags=0x08000000,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(12):
            try:
                with socket.create_connection(("127.0.0.1", 8090), timeout=0.4):
                    break
            except OSError:
                time.sleep(0.3)
    except Exception:
        pass


def normalize_server_url(raw: str) -> str:
    url = (raw or "").strip().rstrip("/")
    if not url:
        return "https://tadbiko.uz"
    url = re.sub(r"^(https?://)?0\.0\.0\.0(?=(:|/|$))", r"\g<1>127.0.0.1", url)
    if not url.startswith(("http://", "https://")):
        if re.match(r"^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?$", url, re.IGNORECASE):
            url = "http://" + url
        else:
            url = "https://" + url
    return url


def normalize_bot_url(raw: str) -> str:
    u = (raw or "").strip().lstrip("@")
    if not u:
        return "https://t.me/Madaminjon01"
    u = u.replace("https://t.me/@", "https://t.me/").replace("http://t.me/@", "https://t.me/")
    if u.startswith(("http://", "https://")):
        return u
    if u.startswith("t.me/"):
        return "https://" + u.replace("t.me/@", "t.me/")
    return f"https://t.me/{u}"


def _dark_input(text: str = "", hint: str = "", password: bool = False) -> TextInput:
    return TextInput(
        text=text, hint_text=hint, password=password, multiline=False,
        size_hint_y=None, height=dp(42),
        background_color=(0.118, 0.161, 0.231, 1), foreground_color=(0.97, 0.98, 0.99, 1),
        cursor_color=(0.06, 0.72, 0.51, 1), padding=[dp(8), dp(8)], font_size="13sp"
    )


def _btn(text: str, bg=(0.063, 0.725, 0.506, 1), h=42) -> Button:
    return Button(
        text=text, size_hint_y=None, height=dp(h),
        background_normal="", background_color=bg, color=(1, 1, 1, 1), bold=True, font_size="13sp"
    )


class MJAdminMobileApp(App):
    def build(self):
        self.title = "MJ_TRADING Admin"
        self.cfg = self._load_cfg()

        root = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))

        # ── Header ──
        hdr = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        if os.path.exists("mj_logo_512.png"):
            hdr.add_widget(Image(source="mj_logo_512.png", size_hint=(None, None), size=(dp(42), dp(42))))
        hdr.add_widget(Label(
            text="[b]MJ_TRADING ADMIN[/b]", markup=True, font_size="16sp",
            color=(0.063, 0.725, 0.506, 1)
        ))
        btn_ref = _btn("Yangilash", bg=(0.145, 0.388, 0.922, 1), h=40)
        btn_ref.size_hint_x = 0.42
        btn_ref.bind(on_press=lambda *_: self.refresh_all())
        hdr.add_widget(btn_ref)
        root.add_widget(hdr)

        # Server + Secret row
        conn_box = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        self.inp_srv = _dark_input(self.cfg.get("server_url", "https://tadbiko.uz"), hint="Server URL")
        self.inp_sec = _dark_input(self.cfg.get("admin_secret", "MJ_ADMIN_2026_SECRET"), hint="Secret", password=True)
        self.inp_sec.size_hint_x = 0.55
        conn_box.add_widget(self.inp_srv)
        conn_box.add_widget(self.inp_sec)
        root.add_widget(conn_box)

        # ── Tabs ──
        tabs = TabbedPanel(do_default_tab=False, tab_height=dp(40))

        # TAB 1: To'lovlar
        t1 = TabbedPanelItem(text="To'lovlar")
        b1_wrap = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(4))
        btn_clr_pay = _btn("Ro'yxatni Tozalash", bg=(0.86, 0.15, 0.15, 1), h=36)
        btn_clr_pay.bind(on_press=lambda *_: self.confirm_clear("payments", "Barcha to'lovlar ro'yxatini o'chirmoqchimisiz?"))
        b1_wrap.add_widget(btn_clr_pay)
        s1 = ScrollView()
        self.pay_list = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None, padding=dp(6))
        self.pay_list.bind(minimum_height=self.pay_list.setter("height"))
        s1.add_widget(self.pay_list)
        b1_wrap.add_widget(s1)
        t1.add_widget(b1_wrap)
        tabs.add_widget(t1)

        # TAB 2: Litsenziyalar
        t2 = TabbedPanelItem(text="Litsenziya")
        b2_wrap = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(4))
        lic_top_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6))
        btn_new_lic = _btn("+ Yangi Kalit", bg=(0.063, 0.725, 0.506, 1), h=38)
        btn_new_lic.bind(on_press=lambda *_: self.open_create_license_popup())
        btn_clr_lic = _btn("Ro'yxatni Tozalash", bg=(0.86, 0.15, 0.15, 1), h=38)
        btn_clr_lic.bind(on_press=lambda *_: self.confirm_clear("licenses", "Barcha litsenziya kalitlarini o'chirmoqchimisiz?"))
        lic_top_row.add_widget(btn_new_lic)
        lic_top_row.add_widget(btn_clr_lic)
        b2_wrap.add_widget(lic_top_row)
        s2 = ScrollView()
        self.lic_list = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None, padding=dp(6))
        self.lic_list.bind(minimum_height=self.lic_list.setter("height"))
        s2.add_widget(self.lic_list)
        b2_wrap.add_widget(s2)
        t2.add_widget(b2_wrap)
        tabs.add_widget(t2)

        # TAB 3: Sozlamalar
        t3 = TabbedPanelItem(text="Sozlamalar")
        s3 = ScrollView()
        b3 = BoxLayout(orientation="vertical", spacing=dp(6), size_hint_y=None, padding=dp(6))
        b3.bind(minimum_height=b3.setter("height"))
        self.set_inputs = {}
        fields = [
            ("price_1m", "1 Oylik narxi:"),
            ("price_3m", "3 Oylik narxi:"),
            ("price_1y", "1 Yillik narxi:"),
            ("price_lifetime", "VIP Umrbod narxi:"),
            ("card_number", "Karta raqami:"),
            ("card_owner", "Karta egasi:"),
            ("admin_username", "Admin Telegram (@username):"),
            ("admin_email", "Admin Email:"),
            ("admin_chat_id", "Admin Chat ID:"),
            ("tg_bot_token", "Obuna Boti Token:"),
            ("bot_url", "Obuna Boti URL (https://t.me/...):"),
            ("public_server_url", "Mijozlar Server URL:"),
        ]
        for k, lbl_txt in fields:
            lbl = Label(text=lbl_txt, size_hint_y=None, height=dp(22), color=(0.58, 0.64, 0.72, 1), font_size="12sp")
            lbl.bind(size=lambda i, v: setattr(i, "text_size", (v[0], None)))
            b3.add_widget(lbl)
            inp = _dark_input("", password=(k == "tg_bot_token"))
            self.set_inputs[k] = inp
            b3.add_widget(inp)

        btn_save = _btn("Sozlamalarni Saqlash")
        btn_save.bind(on_press=lambda *_: self.save_settings())
        b3.add_widget(btn_save)
        s3.add_widget(b3)
        t3.add_widget(s3)
        tabs.add_widget(t3)

        root.add_widget(tabs)
        Clock.schedule_once(lambda *_: self.refresh_all(), 0.4)
        return root

    def _cfg_path(self) -> str:
        return os.path.join(self.user_data_dir, ADMIN_CFG_FILE)

    def _load_cfg(self) -> dict:
        p = self._cfg_path()
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"server_url": "https://tadbiko.uz", "admin_secret": "MJ_ADMIN_2026_SECRET"}

    def _save_cfg(self):
        os.makedirs(self.user_data_dir, exist_ok=True)
        with open(self._cfg_path(), "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2)

    def _headers(self) -> dict:
        return {"X-Admin-Secret": self.inp_sec.text.strip()}

    def _resolve_base(self) -> tuple[str, dict]:
        base = normalize_server_url(self.inp_srv.text)
        hdrs = self._headers()
        self.cfg["server_url"] = base
        self.cfg["admin_secret"] = hdrs["X-Admin-Secret"]
        self._save_cfg()
        return base, hdrs

    def _popup(self, title: str, msg: str):
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        lbl = Label(text=msg, font_size="13sp")
        lbl.bind(size=lambda i, v: setattr(i, "text_size", (v[0], None)))
        box.add_widget(lbl)
        btn = _btn("OK")
        pop = Popup(title=title, content=box, size_hint=(0.86, 0.42))
        btn.bind(on_press=pop.dismiss)
        box.add_widget(btn)
        pop.open()

    def _request_with_fallback(self, method: str, path: str, base: str, hdrs: dict, **kwargs):
        if "127.0.0.1" in base or "localhost" in base:
            ensure_local_license_server(base, force_restart=False)
        req_timeout = kwargs.pop("timeout", 4)
        try:
            r = requests.request(method, f"{base}{path}", headers=hdrs, timeout=req_timeout, **kwargs)
            if r.status_code == 404 and os.name == "nt" and ("127.0.0.1" in base or "localhost" in base):
                ensure_local_license_server(base, force_restart=True)
                r = requests.request(method, f"{base}{path}", headers=hdrs, timeout=req_timeout, **kwargs)
            r.raise_for_status()
            return r, base
        except requests.HTTPError:
            raise
        except Exception:
            if os.name == "nt" and "127.0.0.1" not in base:
                fb = "http://127.0.0.1:8090"
                ensure_local_license_server(fb, force_restart=False)
                r = requests.request(method, f"{fb}{path}", headers=hdrs, timeout=6, **kwargs)
                r.raise_for_status()
                Clock.schedule_once(lambda *_: setattr(self.inp_srv, "text", fb), 0)
                self.cfg["server_url"] = fb
                self._save_cfg()
                return r, fb
            raise

    def refresh_all(self):
        base, hdrs = self._resolve_base()

        def _job():
            try:
                r_st, active_base = self._request_with_fallback("GET", "/admin/settings", base, hdrs, timeout=3)
                st = r_st.json()
                pays = requests.get(f"{active_base}/admin/payments", headers=hdrs, timeout=6).json()
                lics = requests.get(f"{active_base}/admin/licenses", headers=hdrs, timeout=6).json()
                Clock.schedule_once(lambda *_: self._render_all(st, pays, lics), 0)
            except Exception as e:
                err_msg = str(e)
                Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Ulanish Xatosi", _err), 0)

        threading.Thread(target=_job, daemon=True).start()

    def _render_all(self, st: dict, pays, lics):
        if isinstance(st, dict):
            for k, inp in self.set_inputs.items():
                inp.text = str(st.get(k, ""))

        pay_rows = pays.get("payments", []) if isinstance(pays, dict) else (pays or [])
        lic_rows = lics.get("licenses", []) if isinstance(lics, dict) else (lics or [])

        self.pay_list.clear_widgets()
        if not pay_rows:
            self.pay_list.add_widget(Label(
                text="Hozircha to'lovlar yo'q.", size_hint_y=None, height=dp(44),
                color=(0.58, 0.64, 0.72, 1), font_size="13sp"
            ))
        for p in pay_rows[:30]:
            if isinstance(p, dict):
                pid, cname, mid, plan, shot, st_p, akey = (
                    p.get("id"), p.get("client_name"), p.get("machine_id"),
                    p.get("plan_name"), p.get("screenshot_path", ""), p.get("status"), p.get("assigned_key", "")
                )
            else:
                pid, cname, mid, plan, shot, st_p = p[0], p[1], p[2], p[3], p[4], p[5]
                akey = p[6] if len(p) > 6 else ""

            card = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(112), padding=dp(6), spacing=dp(4))
            extra = f" | Kalit: {akey}" if akey else ""
            lbl = Label(
                text=f"#{pid} | {cname} | {plan} [{st_p}]{extra}\nQurilma: {mid}",
                font_size="12sp", color=(0.95, 0.96, 0.98, 1)
            )
            lbl.bind(size=lambda i, v: setattr(i, "text_size", (v[0], None)))
            card.add_widget(lbl)

            row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6))
            if shot and not str(shot).startswith("CHEK_TEXT:"):
                b_img = _btn("Chek", bg=(0.145, 0.388, 0.922, 1), h=36)
                b_img.size_hint_x = 0.55
                b_img.bind(on_press=lambda _, p_id=pid: self._view_receipt(p_id))
                row.add_widget(b_img)

            if st_p != "APPROVED":
                b_ok = _btn("Tasdiqlash", h=36)
                b_ok.bind(on_press=lambda _, p_id=pid: self._pay_action("approve", p_id))
                row.add_widget(b_ok)

            b_no = _btn("Rad etish" if st_p != "APPROVED" else "Ro'yxatdan o'chirish", bg=(0.86, 0.15, 0.15, 1), h=36)
            b_no.bind(on_press=lambda _, p_id=pid: self._pay_action("reject", p_id))
            row.add_widget(b_no)
            card.add_widget(row)
            self.pay_list.add_widget(card)

        self.lic_list.clear_widgets()
        if not lic_rows:
            self.lic_list.add_widget(Label(
                text="Hozircha faol litsenziyalar yo'q.", size_hint_y=None, height=dp(44),
                color=(0.58, 0.64, 0.72, 1), font_size="13sp"
            ))
        for l in lic_rows[:40]:
            if isinstance(l, dict):
                lkey, owner_l, mid_l, plan_l, st_l, exp_l = (
                    l.get("license_key"), l.get("owner_name", "-"), l.get("machine_id"),
                    l.get("plan_name"), l.get("status"), l.get("expires_at")
                )
            else:
                lkey, owner_l, mid_l, plan_l, _, st_l, exp_l = l[0], l[1], l[2], l[3], l[4], l[5], l[6]

            card = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(98), padding=dp(6), spacing=dp(4))
            lbl = Label(
                text=f"{lkey} [{st_l}]\n{owner_l} | {plan_l} | {mid_l or '-'} | {exp_l}",
                font_size="12sp", color=(0.95, 0.96, 0.98, 1)
            )
            lbl.bind(size=lambda i, v: setattr(i, "text_size", (v[0], None)))
            card.add_widget(lbl)

            b_rev = _btn("Bekor Qilish (O'chirish)", bg=(0.86, 0.15, 0.15, 1), h=34)
            b_rev.bind(on_press=lambda _, lk=lkey: self._revoke_key(lk))
            card.add_widget(b_rev)
            self.lic_list.add_widget(card)

    def _view_receipt(self, pid: int):
        base, hdrs = self._resolve_base()

        def _job():
            try:
                r, _ = self._request_with_fallback("GET", f"/admin/payments/image/{pid}", base, hdrs, timeout=12)
                tmp = os.path.join(tempfile.gettempdir(), f"mj_pay_{pid}.png")
                with open(tmp, "wb") as f:
                    f.write(r.content)

                def _show(*_):
                    box = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(8))
                    img = Image(source=tmp, allow_stretch=True, keep_ratio=True)
                    img.reload()
                    box.add_widget(img)
                    btn = _btn("Yopish", bg=(0.145, 0.388, 0.922, 1), h=40)
                    pop = Popup(title=f"Chek #{pid}", content=box, size_hint=(0.92, 0.82))
                    btn.bind(on_press=pop.dismiss)
                    box.add_widget(btn)
                    pop.open()

                Clock.schedule_once(_show, 0)
            except Exception as e:
                err_msg = str(e)
                Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Rasm Xatosi", _err), 0)

        threading.Thread(target=_job, daemon=True).start()

    def open_create_license_popup(self):
        box = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(10))
        inp_owner = _dark_input("", hint="Mijoz ismi / @username")
        inp_mid = _dark_input("", hint="Qurilma ID (ixtiyoriy, masalan MJ-...)")
        sp_plan = Spinner(
            text="1 Oy", values=["1 Oy", "3 Oy", "1 Yil", "Umrbod"],
            size_hint_y=None, height=dp(42),
            background_normal="", background_color=(0.118, 0.161, 0.231, 1), color=(1, 1, 1, 1)
        )
        box.add_widget(inp_owner)
        box.add_widget(inp_mid)
        box.add_widget(sp_plan)
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        b_ok = _btn("Yaratish")
        b_cl = _btn("Bekor qilish", bg=(0.35, 0.4, 0.48, 1))
        pop = Popup(title="Yangi Litsenziya Kaliti", content=box, size_hint=(0.9, 0.52))
        b_cl.bind(on_press=pop.dismiss)

        def _create(*_):
            owner = inp_owner.text.strip() or "Mijoz"
            mid = inp_mid.text.strip().upper()
            plan = sp_plan.text
            days = PLAN_DAYS.get(plan, 30)
            pop.dismiss()
            base, hdrs = self._resolve_base()

            def _job():
                try:
                    r, _ = self._request_with_fallback(
                        "POST", "/admin/licenses/create", base, hdrs,
                        json={"owner_name": owner, "machine_id": mid, "plan_name": plan, "plan_days": days},
                        timeout=10
                    )
                    d = r.json()
                    msg = f"Kalit: {d.get('license_key')}\nMuddat: {d.get('expires_at')}"
                    Clock.schedule_once(lambda *_, _m=msg: (self._popup("Yaratildi", _m), self.refresh_all()), 0)
                except Exception as e:
                    err_msg = str(e)
                    Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Xato", _err), 0)

            threading.Thread(target=_job, daemon=True).start()

        b_ok.bind(on_press=_create)
        row.add_widget(b_ok)
        row.add_widget(b_cl)
        box.add_widget(row)
        pop.open()

    def _pay_action(self, act: str, pid: int):
        base, hdrs = self._resolve_base()

        def _job():
            try:
                r_res, _ = self._request_with_fallback(
                    "POST", f"/admin/payments/{act}", base, hdrs,
                    json={"payment_id": pid}, timeout=10
                )
                r = r_res.json()
                msg = f"Kalit berildi: {r.get('license_key')}" if act == "approve" else "To'lov rad etildi va o'chirildi."
                Clock.schedule_once(lambda *_, _m=msg: (self._popup("Natija", _m), self.refresh_all()), 0)
            except Exception as e:
                err_msg = str(e)
                Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Xato", _err), 0)

        threading.Thread(target=_job, daemon=True).start()

    def confirm_clear(self, target: str, question: str):
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        lbl = Label(text=question, font_size="13sp")
        lbl.bind(size=lambda i, v: setattr(i, "text_size", (v[0], None)))
        box.add_widget(lbl)
        row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        b_yes = _btn("Ha, O'chirish", bg=(0.86, 0.15, 0.15, 1), h=40)
        b_no = _btn("Bekor qilish", bg=(0.35, 0.4, 0.48, 1), h=40)
        pop = Popup(title="Tasdiqlash", content=box, size_hint=(0.86, 0.38))
        b_no.bind(on_press=pop.dismiss)

        def _do(*_):
            pop.dismiss()
            base, hdrs = self._resolve_base()

            def _job():
                try:
                    self._request_with_fallback("POST", f"/admin/{target}/clear", base, hdrs, timeout=8)
                    Clock.schedule_once(lambda *_: (self._popup("Tozalandi", "Ro'yxat to'liq o'chirildi."), self.refresh_all()), 0)
                except Exception as e:
                    err_msg = str(e)
                    Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Xato", _err), 0)

            threading.Thread(target=_job, daemon=True).start()

        b_yes.bind(on_press=_do)
        row.add_widget(b_yes)
        row.add_widget(b_no)
        box.add_widget(row)
        pop.open()

    def _revoke_key(self, lkey: str):
        base, hdrs = self._resolve_base()

        def _job():
            try:
                self._request_with_fallback(
                    "POST", "/admin/licenses/delete", base, hdrs,
                    json={"license_key": lkey}, timeout=8
                )
                Clock.schedule_once(lambda *_: (self._popup("O'chirildi", f"{lkey} bekor qilindi va o'chirildi."), self.refresh_all()), 0)
            except Exception as e:
                err_msg = str(e)
                Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Xato", _err), 0)

        threading.Thread(target=_job, daemon=True).start()

    def save_settings(self):
        payload = {k: inp.text.strip() for k, inp in self.set_inputs.items()}
        if payload.get("public_server_url"):
            payload["public_server_url"] = normalize_server_url(payload["public_server_url"])
        if payload.get("bot_url"):
            payload["bot_url"] = normalize_bot_url(payload["bot_url"])
            self.set_inputs["bot_url"].text = payload["bot_url"]

        base, hdrs = self._resolve_base()

        def _job():
            try:
                _, active_base = self._request_with_fallback(
                    "POST", "/admin/settings", base, hdrs,
                    json={"settings": payload}, timeout=10
                )
                ensure_local_license_server(active_base, force_restart=True)
                Clock.schedule_once(
                    lambda *_: self._popup("Saqlandi", "Sozlamalar saqlandi va tizim yangilandi!"), 0
                )
            except Exception as e:
                err_msg = str(e)
                Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Saqlash Xatosi", _err), 0)

        threading.Thread(target=_job, daemon=True).start()


if __name__ == "__main__":
    MJAdminMobileApp().run()