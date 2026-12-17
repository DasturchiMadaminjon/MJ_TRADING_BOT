"""Admin panel (mj_trading_admin.py) xatolarini tushunarli o'zbekcha xabarga aylantirish.

Tkinter ga bog'liq emas — testlanadi. Asosiy holat: panel noto'g'ri portdagi serverga
(botning dashboardi, 8080) ulanganda /admin/* 404 qaytaradi; xom HTML o'rniga sababi aytiladi.
"""

import re
from urllib.parse import urlparse

LICENSE_SERVER_PORT = 8090  # license_server.py: uvicorn.run(..., port=8090)
BOT_DASHBOARD_PORT = 8080  # bot.py dashboardi (Flask): /admin/* yo'laklari YO'Q

_HTML = re.compile(r"<\s*(!doctype|html|body|h1|title)\b", re.IGNORECASE)


def _is_local(host: str) -> bool:
    return host in ("127.0.0.1", "localhost", "0.0.0.0", "::1")


def explain_http_error(status: int, body: str, url: str) -> str:
    """HTTP xatosi -> foydalanuvchiga tushunarli qisqa matn (xom HTML ko'rsatilmaydi)."""
    parsed = urlparse(url or "")
    host, port = parsed.hostname or "", parsed.port
    base = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else (url or "")

    if status == 404:
        if _is_local(host) and port != LICENSE_SERVER_PORT:
            return (
                f"404: {base} litsenziya serveri emas.\n"
                f"Litsenziya serveri odatda http://127.0.0.1:{LICENSE_SERVER_PORT} da ishlaydi "
                f"({BOT_DASHBOARD_PORT} — botning dashboardi, unda /admin yo'laklari yo'q).\n"
                f"«Server / Domen» maydoniga http://127.0.0.1:{LICENSE_SERVER_PORT} yozing."
            )
        return (
            f"404: {base} da bu yo'lak topilmadi. Manzilni (domen/port) va litsenziya "
            f"serveri (license_server.py) ishlayotganini tekshiring."
        )
    if status in (401, 403):
        return "Admin kaliti (Secret) noto'g'ri. Maydonga serverdagi MJ_ADMIN_SECRET qiymatini yozing."
    if 500 <= status < 600:
        return f"Server xatosi ({status}). license_server.py konsolidagi log qatorlarini tekshiring."

    text = (body or "").strip()
    if _HTML.search(text):
        text = "(server HTML sahifa qaytardi)"
    return f"{status}: {text[:200]}"
