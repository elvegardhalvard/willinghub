#!/bin/sh
# Run as root from a reviewed checkout. Does not enable automatic backups.
set -eu
cd "$(dirname "$0")"
test "$(id -u)" = 0
test -f /home/pi/.config/rclone/rclone.conf
install -d -m 0700 /etc/willinghub-backup /var/lib/willinghub-backup
install -d -m 0755 /usr/local/lib/willinghub-backup /var/lib/willinghub-backup-public
if [ ! -e /etc/willinghub-backup/rclone.conf ]; then
    install -m 0600 /home/pi/.config/rclone/rclone.conf /etc/willinghub-backup/rclone.conf
fi
install -m 0644 willinghub_backup.py /usr/local/lib/willinghub-backup/willinghub_backup.py
install -m 0644 backup_settings.py /usr/local/lib/willinghub-backup/settings.py
for unit in willinghub-backup.service willinghub-backup-manual.service willinghub-backup.timer; do
    install -m 0644 "systemd/$unit" "/etc/systemd/system/$unit"
done
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat > "$tmp" <<'EOF'
pi ALL=(root) NOPASSWD: /usr/bin/systemctl --no-block start willinghub-backup-manual.service, /usr/bin/systemctl disable --now willinghub-backup.timer, /usr/bin/systemctl enable --now willinghub-backup.timer, /usr/bin/python3 -I /usr/local/lib/willinghub-backup/settings.py
EOF
visudo -cf "$tmp"
install -m 0440 "$tmp" /etc/sudoers.d/willinghub-backup
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/willinghub-backup*.service /etc/systemd/system/willinghub-backup.timer
echo "Installed. Automatic backup not enabled by this installer."
