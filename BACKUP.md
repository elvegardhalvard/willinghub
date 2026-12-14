# Willing Hub backup

Do not install until the checkout has been reviewed and tests pass.
Run from the repository:
```sh
python3 -m unittest discover -s tests -p test_backup.py
sudo sh install-backup.sh
sudo systemctl start willinghub-backup-manual.service
sudo systemctl status willinghub-backup-manual.service
sudo journalctl -u willinghub-backup-manual.service -n 30 --no-pager
```
Restart the existing admin and hub services after deployment. Enable the timer only after a verified backup and restore rehearsal:
```sh
sudo systemctl enable --now willinghub-backup.timer
systemctl list-timers willinghub-backup.timer
```

## Settings
Root may create /etc/willinghub-backup/settings.json (mode 0600):
```json
{"upload_mb":100,"monthly_mb":500,"bandwidth_kbs":256}
```
Monthly reservation includes full readback and an allowance for overhead; it is not a measured network byte count. No missed-run catch-up.

## Recovery rehearsal
Keep an independent secure copy of the rclone configuration and OAuth client credentials, including crypt passwords. Never commit them. Use the same OAuth client and account for drive.file access.
On a trusted recovery machine with rclone installed, list the decrypted remote using the recovered configuration:
```sh
umask 077
mkdir -p ~/willinghub-recovery
rclone --config /secure/path/rclone.conf lsf gdrive-crypt:
```
Choose an exact archive name from the listing, then use rclone copyto to download it to the recovery directory. Inspect with tar -tzf before extracting. Extract only trusted archives into a fresh private directory, never directly into /.
Check the recovered database with Python sqlite3 PRAGMA integrity_check. Confirm history and maintenance data before replacing anything. Stop hub and notification services before replacing the live database; preserve the existing database and any WAL/SHM files separately. Restore the database as pi and configuration files as root with mode 0600. Reinstall service definitions from the reviewed repository. Reconfigure Tailscale separately. Restart services and verify live data.
The local verified index is not recovered automatically; unknown remote archives are deliberately never pruned. Do not delete them until manually verified.
