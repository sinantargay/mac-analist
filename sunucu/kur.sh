#!/bin/bash
# Maç Analist — sunucu kurulumu (Ubuntu 22.04/24.04, ör. Oracle Cloud "Always Free").
# Oracle'da sanal makine oluştururken "Gelişmiş seçenekler → Yönetim → cloud-init betiği" kutusuna
# bu dosyanın TAMAMI yapıştırılır. Sadece aşağıdaki KURULUM_KODU satırını değiştirin.
# Kurulum ~5 dk sürer; sonra site https://<IP-tireli>.sslip.io adresinde açılır.
KURULUM_KODU="BURAYA_KOD"
REPO="https://github.com/sinantargay/mac-analist.git"

set -e
# 1 GB bellekli makinelerde takılmasın diye 2 GB takas alanı
if [ ! -f /swapfile ]; then fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab; fi
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git curl debian-keyring debian-archive-keyring apt-transport-https iptables-persistent

# Caddy (otomatik HTTPS)
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
apt-get update -y && apt-get install -y caddy

# uygulama kullanıcısı ve kod
id macanalist >/dev/null 2>&1 || useradd -m -s /bin/bash macanalist
if [ ! -d /opt/mac-analist/.git ]; then git clone "$REPO" /opt/mac-analist; fi
cd /opt/mac-analist
python3 -m venv /opt/mac-analist-venv
/opt/mac-analist-venv/bin/pip install -q -r requirements.txt
mkdir -p veri
chown -R macanalist:macanalist /opt/mac-analist /opt/mac-analist-venv

IP=$(curl -s https://api.ipify.org || curl -s https://ifconfig.me)
ALAN="$(echo "$IP" | tr . -).sslip.io"

cat > /etc/mac-analist.env <<ENV
COK_KULLANICI=1
PROXY_ARKASINDA=1
GUVENLI_CEREZ=1
HOST=127.0.0.1
PORT=8765
MAC_ANALIST_BAT=1
MAC_ANALIST_YENIDEN=1
KURULUM_KODU=$KURULUM_KODU
SITE_ADRESI=https://$ALAN
ENV
chmod 600 /etc/mac-analist.env

cat > /etc/systemd/system/mac-analist.service <<UNIT
[Unit]
Description=Mac Analist
After=network-online.target
Wants=network-online.target

[Service]
User=macanalist
WorkingDirectory=/opt/mac-analist
EnvironmentFile=/etc/mac-analist.env
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/mac-analist-venv/bin/python arayuz.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

# GitHub'daki yeni kodu 10 dakikada bir al: yalnız üst klasördeki kod dosyaları (veri/ klasörüne dokunmaz)
cat > /usr/local/bin/mac-analist-guncelle <<'GUN'
#!/bin/bash
cd /opt/mac-analist && git fetch -q origin || exit 0
for f in $(git ls-tree --name-only origin/master | grep -E '\.(py|html|js|json|txt|md|png)$'); do git checkout -q origin/master -- "$f"; done
GUN
chmod +x /usr/local/bin/mac-analist-guncelle
echo '*/10 * * * * macanalist /usr/local/bin/mac-analist-guncelle >> /opt/mac-analist/veri/guncelleme.log 2>&1' > /etc/cron.d/mac-analist-guncelle

cat > /etc/caddy/Caddyfile <<CADDY
$ALAN {
    encode gzip
    reverse_proxy 127.0.0.1:8765
}
CADDY

# Oracle Ubuntu imajları 80/443'ü varsayılan olarak kapatır
iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
netfilter-persistent save

systemctl daemon-reload
systemctl enable --now mac-analist
systemctl restart caddy
echo "Mac Analist hazir: https://$ALAN/giris?kayit=1&kurulum=$KURULUM_KODU" > /root/MAC_ANALIST_ADRES.txt
