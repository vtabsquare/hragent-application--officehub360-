#!/usr/bin/env bash
# Redeploy OfficeHub360 (hr-agent-officetool) on the droplet.
# Usage (on the droplet):  bash /var/www/hr-agent-officetool/app/deploy/hr-agent-officetool/deploy.sh
set -euo pipefail
ROOT=/var/www/hr-agent-officetool
APP=$ROOT/app
cd "$APP"

echo "==> Pulling latest code"
git fetch --quiet origin
git reset --hard origin/main

echo "==> Python deps"
$ROOT/venv-backend/bin/pip install -q -r backend/requirements.txt
$ROOT/venv-agents/bin/pip install -q -r agents/requirements.txt

echo "==> Socket server deps"
(cd socket-server && npm ci --omit=dev --no-audit --no-fund)

echo "==> Frontend build"
cp $ROOT/shared/frontend.env .env.production.local
npm ci --no-audit --no-fund
NODE_OPTIONS=--max-old-space-size=512 npm run build

echo "==> Restarting services"
systemctl restart hr-agent-backend hr-agent-agents hr-agent-socket
sleep 4
systemctl --no-pager --lines=0 status hr-agent-backend hr-agent-agents hr-agent-socket | grep -E "●|Active:"
curl -fsS http://127.0.0.1:5200/api/health && echo
curl -fsS http://127.0.0.1:5201/agents-api/health >/dev/null && echo "agents ok"
echo "==> Done"
