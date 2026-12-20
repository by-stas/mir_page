#!/usr/bin/env bash
set -euo pipefail
cd /opt/brmiroslav
domain=${1:-}
email=${2:-}
[[ $EUID == 0 && $domain =~ ^([a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}$ && $email == *@*.* ]] || {
  echo 'Запуск: sudo bash deploy/install.sh school.example.org admin@example.org'; exit 1;
}
conf=/etc/nginx/sites-available/brmiroslav
link=/etc/nginx/sites-enabled/brmiroslav
data=/var/lib/brmiroslav
for file in "$conf" "$link" /etc/brmiroslav.env /etc/systemd/system/brmiroslav.service; do
  if [[ -e $file || -L $file ]]; then
    echo "Найден $file. Для обновления см. DEPLOY_LINUX_RU.md"; exit 1
  fi
done
apt-get update
apt-get install -y python3-venv nginx certbot curl openssh-client
id -u brmiroslav >/dev/null 2>&1 || useradd --system --user-group --home-dir "$data" --shell /usr/sbin/nologin brmiroslav
install -d -m 700 -o brmiroslav -g brmiroslav "$data"
if [[ -f "$data/klass.sqlite3" ]]; then
  chown -R brmiroslav:brmiroslav "$data"
fi
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
run=(runuser -u brmiroslav -- env KLASS_DATA_DIR="$data" PYTHONDONTWRITEBYTECODE=1 /opt/brmiroslav/.venv/bin/python)
if [[ ! -f "$data/klass.sqlite3" ]]; then
  "${run[@]}" deploy/create_admin.py
else
  "${run[@]}" -c 'from local_fastapi import server as s
s.migrate()
with s.database() as db:
    if not s.row(db,"SELECT 1 FROM users WHERE role=?", "admin"):
        raise SystemExit("Администратор отсутствует. Выполните deploy/create_admin.py по инструкции.")'
fi
install -m 600 deploy/brmiroslav.env.example /etc/brmiroslav.env
printf '\nKLASS_DOMAIN=%s\n' "$domain" >> /etc/brmiroslav.env
install -m 644 deploy/brmiroslav.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now brmiroslav
curl --retry 10 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:8000/healthz
install -d -m 755 /var/www/brmiroslav-acme
sed '/^}$/q' deploy/nginx.conf | sed "s/example\.com/$domain/g" > "$conf"
ln -s "$conf" "$link"
nginx -t
systemctl enable --now nginx
systemctl reload nginx
bash deploy/https.sh "$domain" "$email"
