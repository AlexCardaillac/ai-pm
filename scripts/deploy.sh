#!/usr/bin/env bash
# Deploy a release on the server (docs/RUNBOOK.md, "Releases and deploys").
#
#   bash scripts/deploy.sh           the newest v* tag, if the timer hasn't handled it yet
#                                    (deploy/systemd/aipm-deploy.timer, every 5 minutes)
#   bash scripts/deploy.sh v1.2.3    that tag, older ones too: the manual rollback
#
# 0. Pull the tag's images. Not there yet (CI still publishing them): stop, try again next run.
# 1. Dump the database to $DEPLOY_BACKUP_DIR (the newest $KEEP_PRE_DEPLOY are kept).
# 2. Check out the tag (the release's compose file and scripts), set AIPM_TAG in .env, pull
#    the images and start them. migrate runs before api and worker; a failed migration
#    leaves the database as it was (one transaction).
# 3. Wait until /api/health reports the new version.
# 4. If a step fails: back to the previous tag and images, and if the schema changed,
#    restore the dump from step 1. A push tells the owner how it went.
#
# The timer handles each tag once: a release that failed isn't retried every 5 minutes, and
# after a manual rollback the timer waits for a newer tag. A deploy that stopped before the
# checkout (images not published yet, dump or checkout failed: nothing changed) is retried. Run it as the user who owns
# /opt/ai-pm (the systemd unit does), not root.
#
# Settings (environment):
#   AIPM_DIR           the checkout with docker-compose.prod.yml and .env  (/opt/ai-pm)
#   DEPLOY_BACKUP_DIR  pre-deploy dumps                      (/var/backups/ai-pm/pre-deploy)
#   DEPLOY_STATE_DIR   remembers the newest tag the timer handled  (~/.local/state/ai-pm)
#   HEALTH_URL         (http://127.0.0.1:8080/api/health)    HEALTH_TIMEOUT  seconds (180)
#   KEEP_PRE_DEPLOY    (5)
#   For tests only: DEPLOY_ENV_FILE (.env), DEPLOY_SKIP_PULL=1, DEPLOY_SKIP_FETCH=1
set -euo pipefail
umask 077

AIPM_DIR=${AIPM_DIR:-/opt/ai-pm}
DEPLOY_BACKUP_DIR=${DEPLOY_BACKUP_DIR:-/var/backups/ai-pm/pre-deploy}
DEPLOY_STATE_DIR=${DEPLOY_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/ai-pm}
HEALTH_URL=${HEALTH_URL:-http://127.0.0.1:8080/api/health}
HEALTH_TIMEOUT=${HEALTH_TIMEOUT:-180}
KEEP_PRE_DEPLOY=${KEEP_PRE_DEPLOY:-5}
ENV_FILE=${DEPLOY_ENV_FILE:-.env}
# Always the pulled images, even while .env still points at docker-compose.build.yml.
export COMPOSE_FILE=docker-compose.prod.yml

log() { echo "deploy: $*"; }

newer() { # is $1 a newer version than $2?
	[ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]
}

current_tag() {
	sed -n "s/^AIPM_TAG='\{0,1\}\([^']*\)'\{0,1\}$/\1/p" "$ENV_FILE" | tail -1
}

set_tag() { # rewrite the AIPM_TAG line of .env in place (keeps its owner and mode)
	local rest
	rest=$(grep -v '^AIPM_TAG=' "$ENV_FILE" || true)
	{
		printf '%s\n' "$rest"
		[ -z "$1" ] || printf "AIPM_TAG='%s'\n" "$1"
	} >"$ENV_FILE"
}

schema() {
	docker compose exec -T db sh -c \
		'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select version_num from alembic_version"' \
		2>/dev/null || true
}

healthy() { # does /api/health report version $1 within HEALTH_TIMEOUT?
	local want=${1#v} got="" waited=0
	while [ "$waited" -lt "$HEALTH_TIMEOUT" ]; do
		got=$(curl -fsS --max-time 5 "$HEALTH_URL" 2>/dev/null | sed -n 's/.*"version": *"\([^"]*\)".*/\1/p') || true
		[ "$got" = "$want" ] && return 0
		sleep 5
		waited=$((waited + 5))
	done
	log "health check: wanted version $want, got '${got:-no answer}'"
	return 1
}

notify() { # notify <key> <title> <body>: a push through the app (best effort)
	docker compose exec -T api python -m app.notify --key "$1" "$2" "$3" >/dev/null 2>&1 ||
		log "could not send the push ($2)"
}

dump_database() { # fails without changing anything; the caller reports it
	if ! mkdir -p "$DEPLOY_BACKUP_DIR" || [ ! -w "$DEPLOY_BACKUP_DIR" ]; then
		log "can't write pre-deploy dumps to $DEPLOY_BACKUP_DIR as $(id -un): check its" \
			"owner and that every parent directory can be entered (namei -l $DEPLOY_BACKUP_DIR)"
		return 1
	fi
	if [ -z "$(docker compose ps -q db 2>/dev/null)" ]; then
		log "database not running: no pre-deploy dump (first install?)"
		return 0
	fi
	local target="$DEPLOY_BACKUP_DIR/pre-deploy_${1}_$(date +%Y-%m-%d_%H%M%S).dump"
	docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
		>"$target.partial" || {
		rm -f "$target.partial"
		log "pre-deploy dump failed"
		return 1
	}
	mv "$target.partial" "$target"
	find "$DEPLOY_BACKUP_DIR" -maxdepth 1 -name 'pre-deploy_*.dump' | sort -r |
		tail -n +"$((KEEP_PRE_DEPLOY + 1))" | xargs -r rm -f --
	DUMP=$target
	log "pre-deploy dump: $target"
}

start_release() { # start_release <tag>: images of .env's AIPM_TAG; fails on a failed step
	if [ "${DEPLOY_SKIP_PULL:-0}" != 1 ]; then
		docker compose pull --quiet || return 1
	fi
	docker compose up -d --wait --wait-timeout "$HEALTH_TIMEOUT" --remove-orphans || return 1
	healthy "$1"
}

rollback() { # rollback <failed tag> <previous tag> <previous commit> <schema before>
	local failed=$1 previous=$2 commit=$3 schema_before=$4
	if [ -z "$previous" ] || [ "$previous" = local ] || [ "$previous" = latest ]; then
		log "$failed failed and there is no earlier release to go back to"
		notify "deploy:$failed:failed" "Deploy of $failed failed" \
			"There was no earlier release to go back to. See journalctl -u aipm-deploy."
		return 1
	fi
	log "$failed failed: rolling back to $previous"
	# The previous release's files: its tag, or the commit that was checked out before.
	if git rev-parse -q --verify "refs/tags/$previous" >/dev/null; then
		commit="refs/tags/$previous"
	fi
	git -c advice.detachedHead=false checkout --quiet --detach "$commit"
	set_tag "$previous"
	local schema_now
	schema_now=$(schema)
	if [ -n "$DUMP" ] && [ "$schema_now" != "$schema_before" ]; then
		log "schema changed ($schema_before -> $schema_now): restoring $DUMP"
		BACKUP_DIR=$DEPLOY_BACKUP_DIR AIPM_DIR=$AIPM_DIR \
			bash scripts/restore.sh "$DUMP" --into-production --yes
	else
		docker compose up -d --wait --wait-timeout "$HEALTH_TIMEOUT" --remove-orphans
	fi
	if healthy "$previous"; then
		log "rolled back to $previous"
		notify "deploy:$failed:rolled-back" "Deploy of $failed failed" \
			"Rolled back to $previous; the app is up. See journalctl -u aipm-deploy."
	else
		log "the rollback to $previous isn't healthy either"
		notify "deploy:$failed:rollback-failed" "Deploy of $failed failed" \
			"The rollback to $previous isn't healthy either. Check the server."
		return 1
	fi
	return 1
}

main() {
	cd "$AIPM_DIR"
	mkdir -p "$DEPLOY_STATE_DIR"
	if command -v flock >/dev/null; then
		exec 9>"$DEPLOY_STATE_DIR/deploy.lock"
		flock -n 9 || { log "another deploy is running"; return 0; }
	fi
	if [ "${DEPLOY_SKIP_FETCH:-0}" != 1 ]; then
		git fetch --quiet --tags --force origin
	fi

	local requested=${1:-} target current handled
	current=$(current_tag)
	handled=$(cat "$DEPLOY_STATE_DIR/handled" 2>/dev/null || true)
	if [ -n "$requested" ]; then
		target=$requested
		git rev-parse -q --verify "refs/tags/$target" >/dev/null || {
			log "no such tag: $target"
			return 2
		}
	else
		target=$(git tag -l 'v*.*.*' --sort=-v:refname | head -1)
		[ -n "$target" ] || return 0 # no release yet
		# Each tag once: not again after it failed, and not after a manual rollback.
		[ -z "$handled" ] && [[ $current == v* ]] && handled=$current
		[ -z "$handled" ] || newer "$target" "$handled" || return 0
	fi
	# The tag reaches GitHub minutes before CI has published its images. Pull them before
	# changing anything: until they can be pulled, the timer just tries again next run.
	if [ "${DEPLOY_SKIP_PULL:-0}" != 1 ] && ! AIPM_TAG=$target docker compose pull --quiet; then
		log "can't pull the images of $target yet (still being published?); nothing changed"
		[ -z "$requested" ] || return 1 # by hand: a failure
		log "the next run tries again"
		return 0
	fi
	log "deploying $target (running: ${current:-none})"
	local commit schema_before
	commit=$(git rev-parse HEAD)
	schema_before=$(schema)
	DUMP=""
	# Until the checkout, nothing has changed: a failure here is retried by the next timer
	# run (the push is sent once, by its key).
	if ! dump_database "$target"; then
		log "$target not deployed: nothing changed"
		notify "deploy:$target:dump" "Deploy of $target didn't start" \
			"The pre-deploy dump failed on the server. See journalctl -u aipm-deploy."
		return 1
	fi
	if ! git -c advice.detachedHead=false checkout --quiet --detach "$target"; then
		log "git checkout $target failed (local changes in $AIPM_DIR?); nothing changed"
		notify "deploy:$target:checkout" "Deploy of $target didn't start" \
			"git checkout failed on the server. See journalctl -u aipm-deploy."
		return 1
	fi
	# From here on the tag counts as handled: a failed release isn't retried.
	if [ -z "$handled" ] || newer "$target" "$handled"; then
		echo "$target" >"$DEPLOY_STATE_DIR/handled"
	fi
	set_tag "$target"
	if start_release "$target"; then
		log "$target is up"
		notify "deploy:$target:ok" "Deployed $target" "The health check passed."
		docker image prune -f >/dev/null 2>&1 || true
		return 0
	fi
	rollback "$target" "$current" "$commit" "$schema_before"
}

# On one line: bash has read the whole script before `git checkout` replaces this file.
main "$@"; exit $?
