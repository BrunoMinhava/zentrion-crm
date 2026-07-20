"""
================================================================================
MODULE: Application Lifespan
================================================================================
Responsibility:
    Handles DB schema init plus the background daemon threads. This moves
    what used to be module-import-time side effects in app/main.py
    (Base.metadata.create_all, ensure_db_schema, and starting the two
    background threads for push notifications + daily DB backup) into
    FastAPI's lifespan context manager instead. The thread-target functions
    themselves (_push_background_loop, _daily_backup_loop) don't change at
    all - we're just moving *when* the threads get started, from
    module-import time to app-startup time. For a real `uvicorn
    app.main:app` run that's operationally the same thing either way.

Data flow:
    FastAPI app startup -> lifespan() -> app.bootstrap.ensure_db_schema
    -> app.database (Base/engine) -> SQLite; also spawns the two daemon
    threads defined in app/services/push_service.py and
    app/services/backup_service.py.

Depends on:
    - app.bootstrap (ensure_db_schema)
    - app.database (Base, engine)
    - app.services.push_service (_push_background_loop)
    - app.services.backup_service (_daily_backup_loop)

Exposes:
    lifespan (FastAPI lifespan context manager, wired into app/main.py)

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import threading
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from app.bootstrap import ensure_db_schema
from app.database import Base, engine
from app.services.push_service import _push_background_loop
from app.services.backup_service import _daily_backup_loop


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Sets up the DB schema and kicks off the background threads when the app starts.

    Runs once when uvicorn starts serving `app`. Creates any missing tables
    via SQLAlchemy metadata, applies any additive schema patches via
    `ensure_db_schema()`, then starts two daemon threads that run for as
    long as the process lives: one polls for due calendar events to push
    notifications for, the other does a daily SQLite backup rotation. Both
    are daemon threads, so they won't block the interpreter from shutting
    down.

    Args:
        app: The FastAPI application instance. Required by the lifespan
            protocol, but we don't actually use it beyond that.

    Returns:
        An async generator that yields once startup work is done, handing
        control back to FastAPI for the app's serving lifetime. There's no
        teardown logic after the yield - the daemon threads just get killed
        when the process exits.
    """
    Base.metadata.create_all(bind=engine)
    ensure_db_schema()

    push_thread = threading.Thread(target=_push_background_loop, daemon=True)
    push_thread.start()

    backup_thread = threading.Thread(target=_daily_backup_loop, daemon=True)
    backup_thread.start()

    yield
