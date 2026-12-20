#!/usr/bin/env bash
set -euo pipefail
cd /opt/brmiroslav
domain=${1:-}
email=${2:-}
[[ $EUID == 0 && $domain =~ ^([a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}$ && $email == *@*.* ]]
grep -Fxq "KLASS_DOMAIN=$domain" /etc/brmiroslav.env
certbot certonly --webroot -w /var/www/brmiroslav-acme --cert-name "$domain" -d "$domain" --email "$email"
conf=/etc/nginx/sites-available/brmiroslav
sed "s/example\.com/$domain/g" deploy/nginx.conf > "$conf"
nginx -t
systemctl reload nginx
install -d /etc/letsencrypt/renewal-hooks/deploy
printf '#!/bin/sh\nnginx -t && systemctl reload nginx\n' > /etc/letsencrypt/renewal-hooks/deploy/brmiroslav
chmod 755 /etc/letsencrypt/renewal-hooks/deploy/brmiroslav
systemctl enable --now certbot.timer
curl -fsS --resolve "$domain:443:127.0.0.1" "https://$domain/healthz"
echo " Сайт https://$domain/"
