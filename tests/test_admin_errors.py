"""utils/admin_errors.py: admin panel xatolarini tushunarli o'zbekcha xabarga aylantirish.

Holat: panel `http://127.0.0.1:8080` (botning Flask dashboardi) ga ulangan, litsenziya serveri
esa 8090 da. /admin/* 404 qaytardi va foydalanuvchiga xom HTML ko'rsatildi.
"""

from utils import admin_errors as ae

HTML_404 = (
    "<!doctype html>\n<html lang=en>\n<title>404 Not Found</title>\n<h1>Not Found</h1>\n"
    "<p>The requested URL was not found on the server.</p>"
)


def test_404_html_from_the_wrong_server_names_the_license_port():
    msg = ae.explain_http_error(404, HTML_404, "http://127.0.0.1:8080/admin/settings")
    assert "<html" not in msg.lower() and "<h1>" not in msg
    assert "8090" in msg and "8080" in msg
    assert "litsenziya serveri" in msg.lower()


def test_404_on_the_license_port_does_not_blame_the_port():
    msg = ae.explain_http_error(404, "Not Found", "http://127.0.0.1:8090/admin/nope")
    assert "8080" not in msg


def test_404_on_a_public_domain_asks_to_check_the_address():
    msg = ae.explain_http_error(404, HTML_404, "https://api.mjtrading.uz/admin/settings")
    assert "api.mjtrading.uz" in msg


def test_wrong_secret_is_explained():
    msg = ae.explain_http_error(403, '{"detail":"Admin kaliti noto\'g\'ri"}', "http://127.0.0.1:8090/admin/settings")
    assert "Secret" in msg


def test_server_error_mentions_status_and_log():
    msg = ae.explain_http_error(500, "Internal Server Error", "http://127.0.0.1:8090/admin/settings")
    assert "500" in msg and "log" in msg.lower()


def test_unknown_status_shows_short_plain_text_body():
    msg = ae.explain_http_error(418, "x" * 1000, "http://127.0.0.1:8090/admin/settings")
    assert msg.startswith("418") and len(msg) < 400


def test_html_body_is_never_echoed_for_other_statuses():
    msg = ae.explain_http_error(502, "<html><body>Bad gateway</body></html>", "https://x.uz/admin/settings")
    assert "<html" not in msg.lower()


def test_license_port_constant_matches_license_server():
    import re
    src = open("license_server.py", encoding="utf-8").read()
    port = int(re.search(r"uvicorn\.run\([^)]*port=(\d+)", src).group(1))
    assert ae.LICENSE_SERVER_PORT == port
