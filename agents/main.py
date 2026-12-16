"""Entry points.

Development:   python -m agents.main            (from the project root)
Production:    gunicorn "agents.wsgi:app" --workers 1 --threads 8 --bind 127.0.0.1:5100
               (exactly ONE worker: the engine runs inside it; a Postgres
               advisory lock also prevents double ticks if two ever run)
"""
from __future__ import annotations

import sys

from .api.app import create_app
from .config import settings as _settings
from .core.runtime import Runtime

# Production runs on real Supabase data. Nothing falls back to the demo organisation by itself: a missing
# data source or missing Supabase settings stops the service here, with the reason.
_problems = _settings.problems()
if _problems:
    sys.exit("[AGENTS] cannot start:" + "".join(("\n  - " + p) for p in _problems))

runtime = Runtime()
app = create_app(runtime)
runtime.start()

if __name__ == "__main__":
    print(f"[AGENTS] API on http://localhost:{runtime.settings.port}/agents-api/health "
          f"(data source: {runtime.settings.data_source})")
    app.run(host="0.0.0.0", port=runtime.settings.port, debug=False, use_reloader=False, threaded=True)
