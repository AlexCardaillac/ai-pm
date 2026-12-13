#!/usr/bin/env bash
# Restore a backup made by scripts/backup.sh (docs/RUNBOOK.md, "Restore a backup").
#
#   bash scripts/restore.sh <dump>                     check: restore into a scratch database
#                                                      (aipm_restore_check) and count rows
#   bash scripts/restore.sh <dump> --into-production   replace the live database: takes a
#                                                      safety dump first, stops the app while
#                                                      it restores, then starts it again
#
# AIPM_DIR and BACKUP_DIR as in backup.sh.
set -euo pipefail
umask 077

AIPM_DIR=${AIPM_DIR:-/opt/ai-pm}
BACKUP_DIR=${BACKUP_DIR:-/var/backups/ai-pm}
export COMPOSE_FILE=${COMPOSE_FILE:-docker-compose.prod.yml}
SCRATCH_DB=aipm_restore_check

usage() {
	echo "usage: bash scripts/restore.sh <dump> [--into-production [--yes]]" >&2
	exit 2
}

[ $# -ge 1 ] || usage
dump=$(realpath "$1")
mode=${2:-check}
[ -f "$dump" ] || { echo "restore: no such file: $1" >&2; exit 1; }
cd "$AIPM_DIR"

db_sh() { docker compose exec -T db sh -c "$1"; }

counts() {
	db_sh "psql -U \"\$POSTGRES_USER\" -d $1 -v ON_ERROR_STOP=1 -At -F ': ' -c \"
		select 'schema version', version_num from alembic_version
		union all select 'tasks', count(*)::text from tasks
		union all select 'projects', count(*)::text from projects
		union all select 'events', count(*)::text from events
		union all select 'newest event', coalesce(max(occurred_at)::text, '-') from events\""
}

case "$mode" in
check)
	db_sh "dropdb -U \"\$POSTGRES_USER\" --if-exists --force $SCRATCH_DB && createdb -U \"\$POSTGRES_USER\" $SCRATCH_DB"
	db_sh "pg_restore -U \"\$POSTGRES_USER\" -d $SCRATCH_DB --no-owner --exit-on-error" <"$dump"
	echo "restore: $dump restored into $SCRATCH_DB:"
	counts "$SCRATCH_DB"
	echo "restore: drop it when done: docker compose exec db dropdb -U aipm $SCRATCH_DB"
	;;
--into-production)
	if [ "${3:-}" != --yes ]; then
		read -r -p "Replace the live database with $dump? Type 'restore' to go on: " answer
		[ "$answer" = restore ] || { echo "restore: cancelled"; exit 1; }
	fi
	mkdir -p "$BACKUP_DIR"
	safety="$BACKUP_DIR/pre-restore_$(date +%Y-%m-%d_%H%M%S).dump"
	db_sh 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' >"$safety"
	echo "restore: safety dump of the current database: $safety"
	docker compose stop web api worker
	db_sh 'dropdb -U "$POSTGRES_USER" --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
	db_sh 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error' <"$dump"
	# migrate runs again first, so an older dump is brought up to this release's schema.
	docker compose up -d --wait
	echo "restore: done. The live database now holds:"
	counts '"$POSTGRES_DB"'
	;;
*) usage ;;
esac
