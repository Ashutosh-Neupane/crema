#!/usr/bin/env bash
# Copy this app's source into the local bench container and (optionally) migrate.
#   scripts/sync-bench.sh            copy only (Python changes need a restart: the bench runs `frappe serve --noreload`)
#   scripts/sync-bench.sh migrate    copy, migrate the site, restart the container
# CONTAINER / SITE override the defaults; a gitignored .bench.env in the app folder can set them for your machine.
set -euo pipefail
if [ -f "$(dirname "$0")/../.bench.env" ]; then . "$(dirname "$0")/../.bench.env"; fi
CONTAINER=${CONTAINER:-frappe-bench-1}
SITE=${SITE:-site1.localhost}
APP_DIR=/home/frappe/frappe-bench/apps/crema
cd "$(dirname "$0")/.."
docker exec "$CONTAINER" rm -rf "$APP_DIR/crema"
docker cp crema "$CONTAINER:$APP_DIR/crema"
docker cp pyproject.toml "$CONTAINER:$APP_DIR/pyproject.toml"
docker exec -u root "$CONTAINER" chown -R frappe "$APP_DIR"
if [ "${1:-}" = "migrate" ]; then
  docker exec "$CONTAINER" bash -c "cd ~/frappe-bench && bench --site $SITE migrate"
fi
if [ "${1:-}" != "noreload" ]; then
  docker restart "$CONTAINER" >/dev/null
  until curl -s -o /dev/null -H "Host: $SITE" "http://localhost:8050/api/method/ping"; do sleep 2; done
fi
echo "synced crema to $CONTAINER ($SITE)"
