#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
cd -- "$(dirname -- "$0")"

if (( EUID != 0 )); then
  echo "Chạy: sudo bash install.sh" >&2
  exit 1
fi
. /etc/os-release
if [[ "$ID" != ubuntu ]] || (( ${VERSION_ID%%.*} < 22 )) || [[ ! -d /run/systemd/system ]]; then
  echo "Cần Ubuntu 22.04 trở lên đang chạy systemd." >&2
  exit 1
fi
exec 9>/run/lock/proxy-desk-install.lock
flock -n 9 || { echo "Một lượt cài khác đang chạy." >&2; exit 1; }
if [[ -n "$(ss -H -ltn 'sport = :5555')" ]] && ! systemctl is-active --quiet proxy-desk.service; then
  echo "Cổng TCP 5555 đang được dùng. Kiểm tra bằng sudo ss -ltnp 'sport = :5555'." >&2
  exit 1
fi

apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv openssl ca-certificates curl
app_dir=/opt/proxy-desk
settings=/etc/proxy-desk
install -d -m 0755 "$app_dir/static"
install -d -m 0700 "$settings"
python3 -m venv "$app_dir/venv"
"$app_dir/venv/bin/python" -m pip install --disable-pip-version-check -r requirements.txt
install -m 0644 server.py requirements.txt "$app_dir/"
install -m 0644 static/index.html static/desk.js static/style.css "$app_dir/static/"

ip_addr=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="src") {print $(i+1);exit}}') || ip_addr=""
ip_addr=${ip_addr:-127.0.0.1}
umask 077
if [[ ! -s "$settings/admin-password" ]]; then
  openssl rand -hex 16 > "$settings/admin-password.new"
  mv "$settings/admin-password.new" "$settings/admin-password"
fi
if [[ ! -s "$settings/tls.key" || ! -s "$settings/tls.crt" ]] || ! openssl x509 -in "$settings/tls.crt" -checkend 86400 -noout >/dev/null; then
  sans="IP:127.0.0.1,DNS:localhost"
  while read -r addr; do
    [[ -z "$addr" ]] || sans+=",IP:$addr"
  done < <(ip -o -4 addr show scope global | awk '{split($4,a,"/"); print a[1]}')
  openssl req -x509 -newkey rsa:3072 -nodes -days 365 -sha256 \
    -subj "/CN=Proxy Desk" -addext "subjectAltName=$sans" \
    -keyout "$settings/tls.key.new" -out "$settings/tls.crt.new" 2>/dev/null
  mv "$settings/tls.key.new" "$settings/tls.key"
  mv "$settings/tls.crt.new" "$settings/tls.crt"
fi
install -m 0644 proxy-desk.service /etc/systemd/system/proxy-desk.service
systemd-analyze verify /etc/systemd/system/proxy-desk.service
systemctl daemon-reload
systemctl enable proxy-desk.service
systemctl restart proxy-desk.service

# A 401 over verified TLS means the service is up and the login is enforced.
code=""
for attempt in {1..20}; do
  code=$(curl --noproxy '*' --silent --cacert "$settings/tls.crt" --max-time 2 \
    --output /dev/null --write-out '%{http_code}' https://127.0.0.1:5555/) || true
  [[ "$code" == 401 ]] && break
  sleep 1
done
if [[ "$code" != 401 ]]; then
  journalctl -u proxy-desk.service -n 15 --no-pager >&2
  exit 1
fi
if command -v ufw >/dev/null && [[ "$(ufw status | head -1)" == "Status: active" ]]; then
  ufw allow 5555/tcp
fi
echo "Dashboard: https://$ip_addr:5555"
echo "Tài khoản: admin"
echo "Xem mật khẩu: sudo cat /etc/proxy-desk/admin-password"
openssl x509 -in "$settings/tls.crt" -noout -fingerprint -sha256
