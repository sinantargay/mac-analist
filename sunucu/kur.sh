#!/bin/bash
# Maç Analist sunucu kurulumu (Ubuntu 24.04; Oracle Cloud "Always Free"). sunucu/olustur.sh bunu cloud-init olarak verir.
# Çıktı hem /var/log/mac-analist-kurulum.log dosyasına hem seri konsola yazılır (Oracle "Console history"de görünür).
exec > >(tee -a /var/log/mac-analist-kurulum.log /dev/ttyS0) 2>&1
KURULUM_KODU="BURAYA_KOD"
REPO="https://github.com/sinantargay/mac-analist.git"
export DEBIAN_FRONTEND=noninteractive
if [ ! -f /swapfile ]; then fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab; fi
iptables -I INPUT 1 -p tcp --dport 80 -j ACCEPT
iptables -I INPUT 1 -p tcp --dport 443 -j ACCEPT
mkdir -p /var/www/durum && ln -sf /var/log/mac-analist-kurulum.log /var/www/durum/log.txt
(cd /var/www/durum && python3 -m http.server 80) & DURUM=$!
apt_() { for i in $(seq 1 40); do apt-get -o DPkg::Lock::Timeout=600 "$@" && return 0; echo "apt tekrar $i"; sleep 15; done; return 1; }
apt_ update -y
apt_ install -y python3 python3-venv python3-pip git curl debian-keyring debian-archive-keyring apt-transport-https iptables-persistent
netfilter-persistent save
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
apt_ update -y
apt_ install -y caddy
id macanalist >/dev/null 2>&1 || useradd -m -s /bin/bash macanalist
for i in 1 2 3 4 5; do [ -d /opt/mac-analist/.git ] && break; git clone "$REPO" /opt/mac-analist || { rm -rf /opt/mac-analist; sleep 20; }; done
cd /opt/mac-analist
python3 -m venv /opt/mac-analist-venv
for i in 1 2 3; do /opt/mac-analist-venv/bin/pip install -q -r requirements.txt && break; sleep 20; done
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
systemctl daemon-reload
systemctl enable --now mac-analist
sleep 5
kill $DURUM
sleep 2
systemctl restart caddy
echo "KURULUM BITTI: https://$ALAN"
