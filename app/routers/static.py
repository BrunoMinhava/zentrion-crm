"""
================================================================================
MODULE: Static Router
================================================================================
Responsibility:
    Static asset / dashboard-shell routes, moved verbatim from app/main.py.
    These serve the SPA shell (dashboard/index.html), whatever static
    assets the dashboard needs, the favicon, and the service-worker script.
    No business logic, no DB access - it's just file serving.

Data flow:
    Browser navigation / <script>/<link> tags -> FastAPI router ->
    filesystem (dashboard/ directory) -> FileResponse

Depends on:
    - app.core.paths (DASH_DIR)

Exposes:
    GET /, GET /dashboard/, GET /dashboard/{asset_path:path},
    GET /favicon.ico, GET /sw.js

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, Response

from app.core.paths import DASH_DIR

router = APIRouter()


@router.get("/")
def root() -> FileResponse:
    """Serve the dashboard SPA shell for the site root.

    Any plain browser navigation to `/` lands here. Always returns the same
    `index.html` - the SPA's own JS router takes it from there for in-page
    navigation.
    """
    return FileResponse(str(DASH_DIR / "index.html"))


@router.get("/dashboard/")
def dashboard_root() -> FileResponse:
    """Serve the dashboard SPA shell for the `/dashboard/` path.

    Handles direct navigation/bookmarks to `/dashboard/`. Returns the same
    `index.html` as the `/` route.
    """
    return FileResponse(str(DASH_DIR / "index.html"))


@router.get("/dashboard/{asset_path:path}")
def dashboard_assets(asset_path: str) -> Response:
    """Serve a static asset from the dashboard/ directory by relative path.

    Fires whenever the browser loads dashboard assets referenced from
    `index.html` - JS, CSS, images, etc. under `dashboard/`.

    Args:
        asset_path: Relative path under `dashboard/` the browser asked for
            (it's a path converter, so it can contain slashes).

    Returns:
        The file at `dashboard/{asset_path}` if it exists, otherwise a JSON
        404 body `{"ok": False, "error": "Not found"}`.
    """
    file_path = DASH_DIR / asset_path
    if file_path.exists() and file_path.is_file():
        return FileResponse(str(file_path))
    return JSONResponse({"ok": False, "error": "Not found"}, status_code=404)


@router.get("/favicon.ico")
def favicon() -> Response:
    """Return an empty 204 for favicon requests - we don't actually serve one."""
    return Response(status_code=204)


@router.get("/sw.js")
def serve_sw() -> FileResponse:
    """Serve the dashboard's service-worker script with the required scope header.

    Fires when the dashboard frontend calls
    `navigator.serviceWorker.register('/sw.js')` (needed for Web Push
    support). The `Service-Worker-Allowed: /` header widens the service
    worker's default scope from just its own directory to the whole site,
    since `sw.js` lives under the dashboard assets but needs to control
    top-level routes too.
    """
    sw_path = DASH_DIR / "sw.js"
    return FileResponse(str(sw_path), media_type="application/javascript",
                        headers={"Service-Worker-Allowed": "/"})
