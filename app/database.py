"""
================================================================================
MODULE: database
================================================================================
Responsibility:
    Sets up the SQLAlchemy engine/session plumbing: the single `engine`,
    the `SessionLocal` factory, the declarative `Base`, and the `get_db()`
    FastAPI dependency that hands out a fresh session per request.

Data flow:
    app.config.DATABASE_URL -> SQLAlchemy engine -> SessionLocal -> get_db()
    -> injected into FastAPI route handlers via Depends(get_db)

Depends on:
    - app.config (DATABASE_URL)

Exposes:
    engine, SessionLocal, Base, get_db()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker, declarative_base
from app.config import DATABASE_URL

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    # By default SQLite connections are tied to the thread that opened them,
    # but FastAPI can serve one request across different threads (worker
    # pools etc), so we relax that here. It's safe because get_db() below
    # gives every request its own short-lived Session.
    connect_args = {"check_same_thread": False}

engine: Engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db() -> Generator[Session, None, None]:
    """Hand out a fresh DB session for a single request, then close it.

    This is the standard FastAPI `Depends(get_db)` pattern: open a Session,
    yield it to the route handler, and make sure it gets closed afterwards
    no matter whether the request succeeded or blew up.

    Returns:
        Generator yielding a single `Session` instance.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
