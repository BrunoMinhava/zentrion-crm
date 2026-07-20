"""
================================================================================
MODULE: Backup Service
================================================================================
Responsibility:
    The daily SQLite backup rotation background loop. Moved verbatim from
    app/main.py - only the thread-target function lives here, the actual
    thread start now happens in app/core/lifespan.py.

Data flow:
    app.core.lifespan (starts the daemon thread) -> this module's
    _daily_backup_loop -> filesystem copy of dados/zentrion.db into
    backups/

Depends on:
    - app.core.paths (BASE_DIR)

Exposes:
    _daily_backup_loop

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import logging
import shutil as _shutil
import time
from datetime import datetime

from app.core.paths import BASE_DIR

logger = logging.getLogger(__name__)


def _daily_backup_loop() -> None:
    """Background thread that copies dados/zentrion.db into backups/ once a day, keeping the most recent 30.

    Started as a daemon thread by `app.core.lifespan.lifespan` on app
    startup, and runs for as long as the process lives. Waits 10s on
    startup (so the app can finish booting before the first copy), then
    loops forever: copy, prune old backups beyond `MAX_BACKUPS`, sleep 24h.

    Returns:
        None - it just runs forever until the process exits. Any
        per-iteration error gets logged but doesn't stop the loop; it
        sleeps and tries again the next day regardless of whether that run
        succeeded or failed.
    """
    BACKUPS_DIR = BASE_DIR / "backups"
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH = BASE_DIR / "dados" / "zentrion.db"
    MAX_BACKUPS = 30
    time.sleep(10)
    while True:
        try:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            dest = BACKUPS_DIR / f"zentrion_backup_{ts}.db"
            _shutil.copy2(str(DB_PATH), str(dest))
            backups = sorted(BACKUPS_DIR.glob("zentrion_backup_*.db"))
            for old in backups[:-MAX_BACKUPS]:
                old.unlink(missing_ok=True)
            logger.info("[Backup] %s", dest.name)
        except Exception as _be:
            logger.error("[Backup] Error: %s", _be, exc_info=True)
        time.sleep(86400)
