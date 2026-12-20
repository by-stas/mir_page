#!/usr/bin/env bash
# Dedicated Ubuntu 24.04 VM only. Do not copy the website or its data here.
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID == 0 && $# == 2 && -f "$2" ]]
web=$(python3 -c 'import ipaddress,sys; print(ipaddress.IPv4Address(sys.argv[1]))' "$1")
read -r kind key _ < "$2"
[[ $kind == ssh-ed25519 && $key =~ ^[a-zA-Z0-9+/=]+$ ]]
ssh-keygen -lf "$2"
if [[ -e /etc/brmiroslav.env || -e /var/lib/brmiroslav || -e /opt/brmiroslav ]]; then
  echo "Используйте отдельную ВМ без сайта"; exit 1
fi
if id shjudge >/dev/null 2>&1 && [[ ! -f /opt/skillhub-gate/gate.py ]]; then
  echo "Имя shjudge уже занято"; exit 1
fi
apt-get update
apt-get install -y podman uidmap dbus-user-session openssh-server
id shjudge >/dev/null 2>&1 || useradd -m -s /bin/bash shjudge
uid=$(id -u shjudge)
grep -q '^shjudge:' /etc/subuid && grep -q '^shjudge:' /etc/subgid || exit 1
[[ $(stat -fc %T /sys/fs/cgroup) == cgroup2fs ]]
dir="/etc/systemd/system/user@$uid.service.d"
install -d "$dir"
printf '[Service]\nDelegate=cpu memory pids\n' > "$dir/limits.conf"
systemctl daemon-reload
loginctl enable-linger shjudge
systemctl restart "user@$uid.service"
install -d -m 755 /opt/skillhub-gate
install -m 644 start.py Containerfile gate.py /opt/skillhub-gate/
install -d -m 755 /etc/ssh/skillhub
printf 'from="%s",restrict,command="/usr/bin/python3 -I -B /opt/skillhub-gate/gate.py" ssh-ed25519 %s\n' "$web" "$key" > /etc/ssh/skillhub/shjudge
chmod 644 /etc/ssh/skillhub/shjudge
# Keep Match at the very end so global sshd directives remain global.
if ! grep -q '^# SkillHub isolated worker$' /etc/ssh/sshd_config; then
cat >> /etc/ssh/sshd_config <<'EOF'

# SkillHub isolated worker
Match User shjudge
    AuthenticationMethods publickey
    AuthorizedKeysFile /etc/ssh/skillhub/shjudge
    ForceCommand /usr/bin/python3 -I -B /opt/skillhub-gate/gate.py
    DisableForwarding yes
    PermitTTY no
    PermitUserRC no
    PasswordAuthentication no
EOF
fi
/usr/sbin/sshd -t
systemctl reload ssh
cd /opt/skillhub-gate
asjudge=(runuser -u shjudge -- env HOME=/home/shjudge XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus")
"${asjudge[@]}" /usr/bin/podman build --pull=always -t localhost/skillhub-judge:7 .
"${asjudge[@]}" env SSH_ORIGINAL_COMMAND=grade-v1 /usr/bin/python3 -I -B gate.py <<'EOF'
{"language":"code","source":"print(42)","inputs":[""]}
EOF
echo "Скопируйте этот публичный ключ ВМ на сервер сайта через доверенный канал"
cat /etc/ssh/ssh_host_ed25519_key.pub
