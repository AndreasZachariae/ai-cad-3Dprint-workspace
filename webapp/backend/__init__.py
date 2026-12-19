"""FastAPI backend of the web UI (spec §13.1, §13.3, §13.4; milestone M6).

Started by `cad serve`. All CAD logic stays in `cadlib`; this package is glue: HTTP routes,
server-sent events, the file watcher, build jobs and headless Claude runs.
"""

from webapp.backend.app import create_app

__all__ = ["create_app"]
