"""
MJ_TRADING — Mobil Mijoz Ilovasi (Android APK / Kivy)
Desktop mj_trading_client.py ning to'liq mobil kloni:
- Qurilma ID (MJ-XXXXXXXXXX)
- Litsenziya aktivatsiya va tekshirish (/api/verify)
- Obuna uchun Telegram botga 1-bosishda o'tish (?start=MACHINE_ID)
- Tariflar, Karta, Tarif tanlash va Chek skrinshotini yuborish (/api/upload_receipt)
- Shaxsiy Gemini + Claude + Telegram kalitlarini saqlash
"""
import os
import re
import json
import uuid
import hashlib
import threading
import webbrowser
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
from kivy.uix.filechooser import FileChooserIconView

Window.clearcolor = (0.059, 0.090, 0.165, 1)  # #0F172A
if os.name == "nt":
    Window.size = (410, 740)
DEFAULT_SERVER_URL = "https://tadbiko.uz"
CONFIG_FILE = "mj_mobile_config.json"


def normalize_server_url(raw: str) -> str:
    url = (raw or "").strip().rstrip("/")
    if not url:
        return DEFAULT_SERVER_URL
    url = re.sub(r"^(https?://)?0\.0\.0\.0(?=(:|/|$))", r"\g<1>127.0.0.1", url)
    if not url.startswith(("http://", "https://")):
        if re.match(r"^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?$", url, re.IGNORECASE):
            url = "http://" + url
        else:
            url = "https://" + url
    return url


def _field_label(text: str) -> Label:
    lbl = Label(
        text=text, size_hint_y=None, height=dp(26),
        halign="left", valign="middle", color=(0.58, 0.64, 0.72, 1), font_size="13sp"
    )
    lbl.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
    return lbl


def _dark_input(text: str = "", hint: str = "", password: bool = False) -> TextInput:
    return TextInput(
        text=text, hint_text=hint, password=password, multiline=False,
        size_hint_y=None, height=dp(44),
        background_color=(0.118, 0.161, 0.231, 1), foreground_color=(0.97, 0.98, 0.99, 1),
        cursor_color=(0.06, 0.72, 0.51, 1), padding=[dp(10), dp(10)], font_size="14sp"
    )


def _accent_btn(text: str, bg=(0.063, 0.725, 0.506, 1)) -> Button:
    return Button(
        text=text, size_hint_y=None, height=dp(46),
        background_normal="", background_color=bg,
        color=(1, 1, 1, 1), bold=True, font_size="14sp"
    )


class MJClientMobileApp(App):
    def build(self):
        self.title = "MJ_TRADING"
        self.cfg = self._load_cfg()
        self.remote_cfg = {}

        root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))

        # ── Header (Logo + Brand + Obuna holati) ──
        hdr = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(10))
        if os.path.exists("mj_logo_512.png"):
            hdr.add_widget(Image(source="mj_logo_512.png", size_hint=(None, None), size=(dp(48), dp(48))))
        title_box = BoxLayout(orientation="vertical")
        title_box.add_widget(Label(
            text="[b]MJ_TRADING[/b]", markup=True, font_size="18sp",
            color=(0.063, 0.725, 0.506, 1), halign="left", size_hint_y=None, height=dp(26)
        ))
        title_box.add_widget(Label(
            text=f"ID: {self.cfg['machine_id']}", font_size="12sp",
            color=(0.58, 0.64, 0.72, 1), halign="left", size_hint_y=None, height=dp(20)
        ))
        hdr.add_widget(title_box)

        self.lbl_status = Label(
            text="Obuna: Tekshirilmoqda...", font_size="13sp", bold=True,
            color=(0.97, 0.44, 0.44, 1), halign="right"
        )
        hdr.add_widget(self.lbl_status)
        root.add_widget(hdr)

        # ── Tabs ──
        tabs = TabbedPanel(do_default_tab=False, tab_height=dp(42))

        # TAB 1: Obuna & Bot
        t1 = TabbedPanelItem(text="Obuna")
        s1 = ScrollView()
        b1 = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None, padding=dp(6))
        b1.bind(minimum_height=b1.setter("height"))
        b1.add_widget(_field_label("Server manzili / Domen:"))
        self.inp_srv = _dark_input(self.cfg.get("server_url", DEFAULT_SERVER_URL))
        b1.add_widget(self.inp_srv)
        b1.add_widget(_field_label("Litsenziya kaliti (MJ-XXXX-XXXX-XXXX):"))
        self.inp_key = _dark_input(self.cfg.get("license_key", ""), hint="MJ-XXXX-XXXX-XXXX")
        b1.add_widget(self.inp_key)

        btn_act = _accent_btn("Obunani Yoqish", bg=(0.063, 0.725, 0.506, 1))
        btn_act.bind(on_press=lambda *_: self.activate_license())
        b1.add_widget(btn_act)

        btn_bot = _accent_btn("Obuna uchun Botga O'tish", bg=(0.145, 0.388, 0.922, 1))
        btn_bot.bind(on_press=lambda *_: self.open_obuna_bot())
        b1.add_widget(btn_bot)

        self.lbl_sub_info = Label(
            text="Holat: Litsenziya kiritilmagan.", size_hint_y=None, height=dp(60),
            color=(0.8, 0.85, 0.9, 1), font_size="13sp"
        )
        b1.add_widget(self.lbl_sub_info)
        s1.add_widget(b1)
        t1.add_widget(s1)
        tabs.add_widget(t1)

        # TAB 2: Shaxsiy Kalitlar
        t2 = TabbedPanelItem(text="Kalitlar")
        s2 = ScrollView()
        b2 = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None, padding=dp(6))
        b2.bind(minimum_height=b2.setter("height"))
        b2.add_widget(_field_label("Telegram Bot Token:"))
        self.inp_tg_tok = _dark_input(self.cfg.get("tg_token", ""), password=True)
        b2.add_widget(self.inp_tg_tok)
        b2.add_widget(_field_label("Telegram Chat ID:"))
        self.inp_tg_cid = _dark_input(self.cfg.get("tg_chat_id", ""))
        b2.add_widget(self.inp_tg_cid)
        b2.add_widget(_field_label("Gemini API Kaliti:"))
        self.inp_gemini = _dark_input(self.cfg.get("gemini_key", ""), password=True)
        b2.add_widget(self.inp_gemini)
        b2.add_widget(_field_label("Claude API Kaliti (ixtiyoriy):"))
        self.inp_claude = _dark_input(self.cfg.get("claude_key", ""), password=True)
        b2.add_widget(self.inp_claude)

        btn_save_k = _accent_btn("Kalitlarni Saqlash")
        btn_save_k.bind(on_press=lambda *_: self.save_personal_keys())
        b2.add_widget(btn_save_k)
        s2.add_widget(b2)
        t2.add_widget(s2)
        tabs.add_widget(t2)

        # TAB 3: To'lov & Tariflar
        t3 = TabbedPanelItem(text="To'lov")
        s3 = ScrollView()
        b3 = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None, padding=dp(6))
        b3.bind(minimum_height=b3.setter("height"))
        self.lbl_tariffs = Label(
            text="Tariflar yuklanmoqda...", size_hint_y=None, height=dp(170),
            color=(0.95, 0.96, 0.98, 1), font_size="14sp", halign="left", valign="top"
        )
        self.lbl_tariffs.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        b3.add_widget(self.lbl_tariffs)

        b3.add_widget(_field_label("Tarifni tanlang:"))
        self.sp_plan = Spinner(
            text="1 Oy", values=["1 Oy", "3 Oy", "1 Yil", "Umrbod"],
            size_hint_y=None, height=dp(42),
            background_normal="", background_color=(0.118, 0.161, 0.231, 1), color=(1, 1, 1, 1)
        )
        b3.add_widget(self.sp_plan)

        b3.add_widget(_field_label("Ismingiz / Telegram @username:"))
        self.inp_cname = _dark_input(self.cfg.get("client_name", ""), hint="@username")
        b3.add_widget(self.inp_cname)

        btn_ref_t = _accent_btn("Tariflarni Yangilash", bg=(0.145, 0.388, 0.922, 1))
        btn_ref_t.bind(on_press=lambda *_: self.refresh_remote_async())
        b3.add_widget(btn_ref_t)

        btn_chk = _accent_btn("Chek Skrinshotini Yuborish", bg=(0.96, 0.62, 0.04, 1))
        btn_chk.bind(on_press=lambda *_: self.choose_receipt())
        b3.add_widget(btn_chk)
        s3.add_widget(b3)
        t3.add_widget(s3)
        t3.bind(on_press=lambda *_: self.refresh_remote_async())
        tabs.add_widget(t3)

        # TAB 4: Admin Aloqa
        t4 = TabbedPanelItem(text="Aloqa")
        b4 = BoxLayout(orientation="vertical", spacing=dp(12), padding=dp(12))
        self.lbl_contact = Label(
            text="MJ_TRADING Qo'llab-quvvatlash\n\nTelegram: @Madaminjon01\nEmail: Madaminjonjorayev09@gmail.com",
            font_size="15sp", color=(0.9, 0.94, 0.98, 1), halign="center"
        )
        b4.add_widget(self.lbl_contact)
        self.btn_adm_tg = _accent_btn("Telegram'da Yozish (@Madaminjon01)", bg=(0.145, 0.388, 0.922, 1))
        self.btn_adm_tg.bind(on_press=lambda *_: self.open_admin_tg())
        b4.add_widget(self.btn_adm_tg)
        t4.add_widget(b4)
        tabs.add_widget(t4)

        root.add_widget(tabs)
        Clock.schedule_once(lambda *_: self.refresh_remote_async(), 0.3)
        return root

    def _cfg_path(self) -> str:
        return os.path.join(self.user_data_dir, CONFIG_FILE)

    def _load_cfg(self) -> dict:
        p = self._cfg_path()
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    d = json.load(f)
                    if d.get("machine_id"):
                        return d
            except Exception:
                pass
        mid = "MJ-" + hashlib.sha256(str(uuid.uuid4()).encode()).hexdigest()[:10].upper()
        d = {
            "server_url": DEFAULT_SERVER_URL, "license_key": "", "machine_id": mid,
            "tg_token": "", "tg_chat_id": "", "gemini_key": "", "claude_key": "", "client_name": ""
        }
        self._save_cfg(d)
        return d

    def _save_cfg(self, data: dict = None):
        os.makedirs(self.user_data_dir, exist_ok=True)
        with open(self._cfg_path(), "w", encoding="utf-8") as f:
            json.dump(data or self.cfg, f, indent=2)

    def _popup(self, title: str, msg: str):
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        lbl = Label(text=msg, font_size="14sp")
        lbl.bind(size=lambda i, v: setattr(i, "text_size", (v[0], None)))
        box.add_widget(lbl)
        btn = _accent_btn("OK")
        pop = Popup(title=title, content=box, size_hint=(0.86, 0.42))
        btn.bind(on_press=pop.dismiss)
        box.add_widget(btn)
        pop.open()

    def _server_url(self) -> str:
        u = normalize_server_url(self.inp_srv.text)
        self.cfg["server_url"] = u
        self._save_cfg()
        return u

    def _post_with_fallback(self, path: str, url: str, **kwargs):
        try:
            r = requests.post(f"{url}{path}", **kwargs)
            return r, url
        except Exception:
            if os.name == "nt" and "127.0.0.1" not in url:
                fb = "http://127.0.0.1:8090"
                r = requests.post(f"{fb}{path}", **kwargs)
                self.cfg["server_url"] = fb
                self._save_cfg()
                Clock.schedule_once(lambda *_: setattr(self.inp_srv, "text", fb), 0)
                return r, fb
            raise

    def refresh_remote_async(self):
        url = self._server_url()
        key = self.inp_key.text.strip().upper()
        mid = self.cfg["machine_id"]

        def _job():
            active_url = url
            try:
                r = requests.get(f"{active_url}/api/config", timeout=2.5)
                if r.status_code == 200:
                    self.remote_cfg = r.json()
                    Clock.schedule_once(lambda *_: self._render_tariffs(), 0)
            except Exception:
                if os.name == "nt" and "127.0.0.1" not in active_url:
                    try:
                        r2 = requests.get("http://127.0.0.1:8090/api/config", timeout=2)
                        if r2.status_code == 200:
                            active_url = "http://127.0.0.1:8090"
                            self.remote_cfg = r2.json()
                            self.cfg["server_url"] = active_url
                            self._save_cfg()
                            Clock.schedule_once(lambda *_: (
                                setattr(self.inp_srv, "text", active_url),
                                self._render_tariffs()
                            ), 0)
                    except Exception:
                        Clock.schedule_once(lambda *_: setattr(
                            self.lbl_tariffs, "text",
                            "Serverga ulanib bo'lmadi. Serverni yoqib 'Tariflarni Yangilash' ni bosing."
                        ), 0)
                else:
                    Clock.schedule_once(lambda *_: setattr(
                        self.lbl_tariffs, "text",
                        "Serverga ulanib bo'lmadi. Internet yoki Server URL ni tekshiring."
                    ), 0)
            if key:
                self._verify_sync(active_url, key, mid, silent=True)
            else:
                Clock.schedule_once(lambda *_: self._set_active_ui(False, "Litsenziya kiritilmagan."), 0)

        threading.Thread(target=_job, daemon=True).start()

    def _render_tariffs(self):
        rc = self.remote_cfg or {}
        p1m = rc.get("price_1m", "15")
        p3m = rc.get("price_3m", "40")
        p1y = rc.get("price_1y", "120")
        plf = rc.get("price_lifetime", "250")
        txt = (
            f"1 Oylik: {p1m}\n"
            f"3 Oylik: {p3m}\n"
            f"1 Yillik: {p1y}\n"
            f"VIP Umrbod: {plf}\n\n"
            f"Karta: {rc.get('card_number', '-')}\n"
            f"Egasi: {rc.get('card_owner', '-')}"
        )
        self.lbl_tariffs.text = txt
        adm_u = rc.get("admin_username", "@Madaminjon01")
        adm_e = rc.get("admin_email", "Madaminjonjorayev09@gmail.com")
        self.lbl_contact.text = f"MJ_TRADING Qo'llab-quvvatlash\n\nTelegram: {adm_u}\nEmail: {adm_e}"
        self.btn_adm_tg.text = f"Telegram'da Yozish ({adm_u})"

    def _verify_sync(self, url: str, key: str, mid: str, silent: bool = False):
        try:
            r = requests.post(
                f"{url}/api/verify",
                json={"license_key": key, "machine_id": mid},
                timeout=6
            ).json()
            if r.get("valid"):
                exp = r.get("expires_at", "")
                p_nm = r.get("plan_name") or r.get("plan")
                Clock.schedule_once(lambda *_, _pn=p_nm, _ex=exp: self._set_active_ui(True, f"Faol ({_pn} | {_ex})"), 0)
            else:
                rs = r.get("reason", "Faol emas")
                Clock.schedule_once(lambda *_, _rs=rs: self._set_active_ui(False, _rs), 0)
                if not silent:
                    Clock.schedule_once(lambda *_, _rs=rs: self._popup("Xato", _rs), 0)
        except Exception as e:
            if not silent:
                err_msg = str(e)
                Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Aloqa Xatosi", _err), 0)

    def _set_active_ui(self, ok: bool, detail: str):
        if ok:
            self.lbl_status.text = "Obuna: FAOL"
            self.lbl_status.color = (0.063, 0.725, 0.506, 1)
        else:
            self.lbl_status.text = "Obuna: Faol emas"
            self.lbl_status.color = (0.97, 0.44, 0.44, 1)
        self.lbl_sub_info.text = detail

    def activate_license(self):
        key = self.inp_key.text.strip().upper()
        if not key:
            self._popup("Diqqat", "Litsenziya kalitini kiriting!")
            return
        url = self._server_url()
        mid = self.cfg["machine_id"]
        self.cfg["license_key"] = key
        self._save_cfg()

        def _job():
            try:
                res, _ = self._post_with_fallback(
                    "/api/verify", url,
                    json={"license_key": key, "machine_id": mid},
                    timeout=10
                )
                r = res.json()
                if r.get("ok") or r.get("valid"):
                    p_nm = r.get("plan_name") or r.get("plan")
                    Clock.schedule_once(lambda *_, _pn=p_nm, _ex=r.get("expires_at"): self._set_active_ui(True, f"Faol ({_pn} | {_ex})"), 0)
                    Clock.schedule_once(lambda *_: self._popup("Muvaffaqiyatli", "Obuna faollashtirildi!"), 0)
                else:
                    rs = r.get("reason") or r.get("detail") or "Kalit xato"
                    Clock.schedule_once(lambda *_, _rs=rs: (self._set_active_ui(False, _rs), self._popup("Rad etildi", _rs)), 0)
            except Exception as e:
                err_msg = str(e)
                Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Server Xatosi", _err), 0)

        threading.Thread(target=_job, daemon=True).start()

    def open_obuna_bot(self):
        bot_url = (self.remote_cfg.get("bot_url") or "https://t.me/Madaminjon01").strip().rstrip("/")
        bot_url = bot_url.replace("https://t.me/@", "https://t.me/").replace("http://t.me/@", "https://t.me/")
        if not bot_url.startswith(("http://", "https://")):
            bot_url = "https://t.me/" + bot_url.lstrip("@")
        sep = "&" if "?" in bot_url else "?"
        webbrowser.open(f"{bot_url}{sep}start={self.cfg['machine_id']}")

    def open_admin_tg(self):
        u = (self.remote_cfg.get("admin_username") or "@Madaminjon01").strip().lstrip("@")
        webbrowser.open(f"https://t.me/{u}")

    def save_personal_keys(self):
        self.cfg["tg_token"] = self.inp_tg_tok.text.strip()
        self.cfg["tg_chat_id"] = self.inp_tg_cid.text.strip()
        self.cfg["gemini_key"] = self.inp_gemini.text.strip()
        self.cfg["claude_key"] = self.inp_claude.text.strip()
        self._save_cfg()
        self._popup("Saqlandi", "Shaxsiy API va Telegram kalitlaringiz qurilmaga saqlandi!")

    def choose_receipt(self):
        cname = self.inp_cname.text.strip() or "MobileUser"
        plan = self.sp_plan.text or "1 Oy"
        self.cfg["client_name"] = cname
        self._save_cfg()

        fc = FileChooserIconView(filters=["*.png", "*.jpg", "*.jpeg", "*.webp"])
        box = BoxLayout(orientation="vertical", spacing=dp(8))
        box.add_widget(fc)
        btn = _accent_btn("Tanlangan Chekni Yuborish")
        pop = Popup(title=f"Chek Rasmini Tanlang ({plan})", content=box, size_hint=(0.94, 0.85))

        def _send(*_):
            if not fc.selection:
                return
            path = fc.selection[0]
            pop.dismiss()

            up_url = self._server_url()
            up_mid = self.cfg["machine_id"]

            def _upload():
                try:
                    with open(path, "rb") as f:
                        res, _ = self._post_with_fallback(
                            "/api/upload_receipt", up_url,
                            data={
                                "client_name": cname,
                                "machine_id": up_mid,
                                "plan_name": plan,
                            },
                            files={"file": f},
                            timeout=15
                        )
                    r = res.json()
                    msg = r.get("message", "Chek yuborildi!")
                    Clock.schedule_once(lambda *_, _m=msg: self._popup("Natija", _m), 0)
                except Exception as e:
                    err_msg = str(e)
                    Clock.schedule_once(lambda *_, _err=err_msg: self._popup("Yuklash Xatosi", _err), 0)

            threading.Thread(target=_upload, daemon=True).start()

        btn.bind(on_press=_send)
        box.add_widget(btn)
        pop.open()


if __name__ == "__main__":
    MJClientMobileApp().run()