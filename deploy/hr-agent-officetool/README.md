# OfficeHub360 — DigitalOcean droplet deployment (hr-agent-officetool)

Shared droplet (other apps already use :80/:443, 3000, 3005, 8001-8003, 6379).

| Piece          | Internal          | Public (bare IP)          |
|----------------|-------------------|---------------------------|
| Frontend       | nginx static      | `http://<IP>:8090`        |
| Agents API     | 127.0.0.1:5201    | `http://<IP>:8090/agents-api` |
| Flask backend  | 127.0.0.1:5200    | `http://<IP>:8091`        |
| Socket server  | 127.0.0.1:4201    | `http://<IP>:8092`        |

Layout on the server:
```
/var/www/hr-agent-officetool/
  app/            git clone of this repo (dist/ built here)
  shared/         backend.env, agents.env, socket.env, frontend.env  (never in git)
  venv-backend/   venv-agents/
```
Services: `hr-agent-backend`, `hr-agent-agents`, `hr-agent-socket` (systemd).
Logs: `journalctl -u hr-agent-backend -f`

Redeploy: `bash /var/www/hr-agent-officetool/app/deploy/hr-agent-officetool/deploy.sh`

When DNS is ready: replace `nginx-bare-ip.conf` with server_name blocks on 80,
run certbot, update `shared/frontend.env` (VITE_*) + FRONTEND_BASE_URL / CORS_ORIGIN /
GOOGLE_REDIRECT_URI in `shared/backend.env`, then rerun deploy.sh.

The files in `deploy/` one level up (ecosystem.config.cjs, setup-droplet.sh, nginx.conf)
are the older PM2-based setup and are not used by this deployment.
