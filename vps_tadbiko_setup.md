# tadbiko.uz — VPS Serverda Nginx / Caddy + Systemd Sozlash Yo'riqnomasi

## 1. Domen DNS Sozlamasi
Domen boshqaruv panelidan (registratorda) quyidagi `A` yozuvini qo'shing:
- **Type:** `A`
- **Name:** `@` (va `www` uchun ham `@` yoki CNAME)
- **Value:** `<VPS_SERVER_IP_MANZILI>`

---

## 2. VPS da `license_server.py` ni 24/7 Yoqish (Ubuntu / Debian)

Serverga SSH orqali kirib, loyihani `/opt/mj_trading` papkasiga joylang:

```bash
sudo apt update && sudo apt install -y python3-venv python3-pip
cd /opt/mj_trading
python3 -m venv venv
./venv/bin/pip install fastapi uvicorn python-multipart requests
```

Systemd servisi yarating (`/etc/systemd/system/mj-license.service`):

```ini
[Unit]
Description=MJ_TRADING License Server
After=network.target

[Service]
User=root
WorkingDirectory=/opt/mj_trading
Environment="MJ_ADMIN_SECRET=MJ_ADMIN_2026_SECRET"
ExecStart=/opt/mj_trading/venv/bin/python license_server.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Servisni yoqing:

```bash
sudo systemctl daemon-reload
sudo systemctl enable mj-license
sudo systemctl start mj-license
sudo systemctl status mj-license
```

---

## 3. Caddy Orqali `https://tadbiko.uz` ni Ulash (Eng Oson Usul — Avto SSL)

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.tar.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```

`/etc/caddy/Caddyfile` faylini quyidagicha yozing:

```caddy
tadbiko.uz {
    reverse_proxy 127.0.0.1:8090
}
```

Caddy ni qayta yuklang:

```bash
sudo systemctl reload caddy
```

---

## 4. Yoki Nginx + Certbot Orqali Ulash (Alternativ)

`/etc/nginx/sites-available/tadbiko.uz`:

```nginx
server {
    listen 80;
    server_name tadbiko.uz www.tadbiko.uz;

    client_max_body_size 20M;

    location / {
        proxy_pass http://127.0.0.1:8090;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Yoqish va SSL olish:

```bash
sudo ln -s /etc/nginx/sites-available/tadbiko.uz /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d tadbiko.uz -d www.tadbiko.uz
```

---

## 5. Tekshirish
Brauzerda **`https://tadbiko.uz/api/config`** ni oching — JSON javob chiqsa, server tayyor! Endi **Admin Panel** va **Mijoz Ilovasi** avtomatik `https://tadbiko.uz` ga ulanib ishlaydi.
