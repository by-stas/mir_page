#!/usr/bin/env bash
# Website only. Run once without arguments to create a key, then pass IP and host key file.
set -euo pipefail
cd /opt/brmiroslav
[[ $EUID == 0 && -f /etc/brmiroslav.env && ! -e /opt/skillhub-gate ]]
dir=/etc/skillhub-judge
install -d -m 750 -o root -g brmiroslav "$dir"
if [[ ! -e "$dir/client" ]]; then
  ssh-keygen -q -t ed25519 -N '' -f "$dir/client" -C skillhub-check
fi
chown brmiroslav:brmiroslav "$dir/client"
chmod 400 "$dir/client"
if [[ $# == 0 ]]; then
  cat "$dir/client.pub"
  exit
fi
[[ $# == 2 && -f "$2" ]]
ip=$(python3 -c 'import ipaddress,sys; a=ipaddress.IPv4Address(sys.argv[1]); assert not (a.is_loopback or a.is_unspecified or a.is_multicast or a.is_link_local);print(a)' "$1")
if ip -o -4 address show | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$ip"; then
  echo 'Используйте адрес отдельной ВМ'; exit 1
fi
read -r kind key _ < "$2"
[[ $kind == ssh-ed25519 && $key =~ ^[a-zA-Z0-9+/=]+$ ]]
ssh-keygen -lf "$2"
printf '%s ssh-ed25519 %s\n' "$ip" "$key" > "$dir/known_hosts"
chmod 644 "$dir/known_hosts"
runuser -u brmiroslav -- env SKILLHUB_JUDGE_IP="$ip" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python deploy/check-judge.py
sed -i '/^SKILLHUB_JUDGE_IP=/d' /etc/brmiroslav.env
printf '\nSKILLHUB_JUDGE_IP=%s\n' "$ip" >> /etc/brmiroslav.env
systemctl restart brmiroslav
curl --retry 10 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:8000/healthz
