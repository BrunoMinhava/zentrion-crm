"""
================================================================================
MODULE: FastAPI Application Factory
================================================================================
Responsibility:
    This is the FastAPI app factory - it wires up the lifespan and includes
    the routers, that's about it. We keep it deliberately thin: all the
    actual routing/business logic lives in app/routers/* and app/services/*,
    and app/core/lifespan.py handles the DB schema bootstrap plus the two
    background daemon threads (push notifications, daily DB backup). Check
    the project decomposition report if you need the full route-to-file
    mapping.

Data flow:
    uvicorn app.main:app -> FastAPI(lifespan=...) -> app.core.lifespan
    (DB schema init + background threads) -> app.routers.* (mounted here)
    -> app.services.* -> SQLAlchemy ORM -> SQLite

Depends on:
    - app.core.lifespan (lifespan)
    - app.routers.calendar, app.routers.crm, app.routers.nefs,
      app.routers.orcamentos, app.routers.push, app.routers.static,
      app.routers.sync

Exposes:
    app (the FastAPI application instance, the ASGI entrypoint)

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from fastapi import FastAPI

from app.core.lifespan import lifespan
from app.routers import calendar as calendar_router
from app.routers import crm as crm_router
from app.routers import nefs as nefs_router
from app.routers import orcamentos as orcamentos_router
from app.routers import push as push_router
from app.routers import static as static_router
from app.routers import sync as sync_router

app = FastAPI(lifespan=lifespan)

app.include_router(static_router.router)
app.include_router(calendar_router.router)
app.include_router(sync_router.router)
app.include_router(push_router.router)
app.include_router(crm_router.router)
app.include_router(nefs_router.router)
app.include_router(orcamentos_router.router)
