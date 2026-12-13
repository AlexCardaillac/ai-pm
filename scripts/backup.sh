#!/usr/bin/env bash
# Nightly Postgres backup of the production stack (deploy/systemd/aipm-backup.timer).
#
#   bash scripts/backup.sh
#
# 1. pg_dump (custom format) into $BACKUP_DIR/daily, checked with pg_restore --list.
# 2. On Sundays, a copy into $BACKUP_DIR/weekly.
# 3. Keeps the newest $KEEP_DAILY daily and $KEEP_WEEKLY weekly dumps.
# 4. Mirrors $BACKUP_DIR to $USB_DIR/ai-pm if the USB drive is mounted. If it isn't, the
#    SSD backup is kept and the script exits 1, so `systemctl --failed` shows it.
#
# Settings (environment; the systemd unit also reads /opt/ai-pm/backup.env):
#   AIPM_DIR         where docker-compose.prod.yml and .env are   (default /opt/ai-pm)
#   BACKUP_DIR       backups on the SSD                           (default /var/backups/ai-pm)
#   USB_DIR          USB drive mount point; empty skips the copy  (default /mnt/aipm-usb)
#   KEEP_DAILY       (default 14)          KEEP_WEEKLY   (default 8)
#   USB_CHECK_MOUNT  1 = USB_DIR must be a mount point (default); 0 = any directory (tests)
set -euo pipefail
umask 077

AIPM_DIR=${AIPM_DIR:-/opt/ai-pm}
BACKUP_DIR=${BACKUP_DIR:-/var/backups/ai-pm}
USB_DIR=${USB_DIR-/mnt/aipm-usb}
KEEP_DAILY=${KEEP_DAILY:-14}
KEEP_WEEKLY=${KEEP_WEEKLY:-8}
USB_CHECK_MOUNT=${USB_CHECK_MOUNT:-1}
export COMPOSE_FILE=${COMPOSE_FILE:-docker-compose.prod.yml}

log() { echo "backup: $*"; }

# Keep the newest $2 dumps in directory $1 (names sort by date).
prune() {
	find "$1" -maxdepth 1 -name 'aipm_*.dump' | sort -r | tail -n +"$(($2 + 1))" | xargs -r rm -f --
}

usb_ready() {
	if [ "$USB_CHECK_MOUNT" = 1 ]; then
		mountpoint -q "$USB_DIR"
	else
		[ -d "$USB_DIR" ]
	fi
}

cd "$AIPM_DIR"
mkdir -p "$BACKUP_DIR/daily" "$BACKUP_DIR/weekly"

target="$BACKUP_DIR/daily/aipm_$(date +%Y-%m-%d_%H%M%S).dump"
partial="$target.partial"
trap 'rm -f "$partial"' EXIT

docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' >"$partial"
# A dump that pg_restore can't read is no backup.
docker compose exec -T db pg_restore --list >/dev/null <"$partial"
mv "$partial" "$target"
log "wrote $target ($(du -h "$target" | cut -f1))"

if [ "$(date +%u)" = 7 ]; then
	cp "$target" "$BACKUP_DIR/weekly/"
	log "kept a weekly copy"
fi
prune "$BACKUP_DIR/daily" "$KEEP_DAILY"
prune "$BACKUP_DIR/weekly" "$KEEP_WEEKLY"

[ -n "$USB_DIR" ] || exit 0
if ! usb_ready; then
	log "WARNING: $USB_DIR is not mounted, so there is no second copy tonight"
	exit 1
fi
for kind in daily weekly; do
	mkdir -p "$USB_DIR/ai-pm/$kind"
	cp -n "$BACKUP_DIR/$kind"/aipm_*.dump "$USB_DIR/ai-pm/$kind/" 2>/dev/null || true
done
prune "$USB_DIR/ai-pm/daily" "$KEEP_DAILY"
prune "$USB_DIR/ai-pm/weekly" "$KEEP_WEEKLY"
sync
log "copied to $USB_DIR/ai-pm"
