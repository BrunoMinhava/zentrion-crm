"""
================================================================================
MODULE: bootstrap
================================================================================
Responsibility:
    A hand-rolled, idempotent SQLite schema migration runner. On startup it
    looks at the live database, adds whatever columns/tables/indexes newer
    versions of the models expect but an older on-disk DB is missing, and
    backfills sensible defaults into the newly-added columns. This stands in
    for a proper migration framework (Alembic etc) since it's a small demo
    project and didn't need one.

Data flow:
    app.main startup -> app.bootstrap.ensure_db_schema() -> inspects/alters
    the SQLite file at app.database.engine's URL -> models.py can then assume
    the schema matches its Column definitions.

Depends on:
    - app.database (engine)

Exposes:
    ensure_db_schema()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import logging
from typing import Set

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

from app.database import engine

logger = logging.getLogger(__name__)


def _column_names(table_name: str) -> Set[str]:
    """Return the column names a table currently has, or empty if it doesn't exist yet.

    `_ensure_column` uses this to check whether an ADD COLUMN is even
    needed, and `ensure_db_schema` reuses it as a general "does this table
    exist" guard throughout.

    Args:
        table_name: name of the table to inspect.

    Returns:
        Set of column name strings. Empty set if the table is missing or the
        inspection itself blows up — either way, we treat it as "nothing to
        migrate yet".
    """
    insp = inspect(engine)
    try:
        return {c["name"] for c in insp.get_columns(table_name)}
    except Exception:
        logger.warning("Failed to inspect columns for table '%s'; treating as absent.", table_name)
        return set()


def _table_names() -> Set[str]:
    """Return every table name currently present in the database.

    Returns:
        Set of table name strings. Empty set if inspection fails.
    """
    insp = inspect(engine)
    try:
        return set(insp.get_table_names())
    except Exception:
        logger.warning("Failed to list tables in the database.")
        return set()


def _ensure_column(conn: Connection, table_name: str, column_name: str, column_sql: str) -> None:
    """Add a column to a table via ALTER TABLE, if it's not already there.

    This is the workhorse of the whole migration runner — called once per
    (table, column) pair a newer model version needs, and it's a no-op if
    the column already exists. That's what makes it safe to call on every
    app restart (idempotent).

    Args:
        conn: an open SQLAlchemy connection/transaction to execute against.
        table_name: table to alter.
        column_name: column to add if missing.
        column_sql: the SQL type/default clause for the new column (e.g.
            "TEXT" or "INTEGER DEFAULT 0"). Must be a hardcoded literal —
            see the safety note on `ensure_db_schema`.

    Notes:
        Quietly does nothing if the table itself doesn't exist yet (`cols`
        comes back empty) — `ensure_db_schema` only ever calls this after
        it's already confirmed the table is there.
    """
    cols = _column_names(table_name)
    if cols and column_name not in cols:
        # SECURITY NOTE: yes, this f-string builds raw DDL (ALTER TABLE ...
        # ADD COLUMN ...) instead of using bound parameters. That's not
        # sloppiness — SQLAlchemy's `text()` binding can only parameterize
        # *values*, not identifiers like table/column names or type clauses,
        # and standard SQL has no way to parameterize DDL identifiers either.
        # This is only safe because every call site below passes hardcoded
        # string literals, never user input or anything derived from a
        # request. If this function ever gets reused with a caller-supplied
        # table/column/type, it MUST be checked against an allowlist first —
        # do not let user-supplied strings anywhere near `column_name` or
        # `column_sql`.
        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}"))


def ensure_db_schema() -> None:
    """Bring the SQLite schema up to date with the current models, safely repeatable.

    Runs once at application startup (see app.main). Since this demo project
    doesn't have a formal migration framework, this function does the job by
    hand: for each table it adds any columns the models now expect but the
    on-disk file predates, creates any newer tables/indexes that aren't there
    yet, and runs a few one-off backfill UPDATEs so older rows pick up sane
    defaults for the newly-added columns (e.g. `estado = 'Pendente'` where
    it's NULL). Every operation here is safe to run again and again — columns
    and tables are only created if missing, and the UPDATEs are scoped with
    WHERE clauses that only touch rows still sitting on NULL/blank
    placeholder values.

    Only runs against SQLite (checked via the `DATABASE_URL` prefix), since
    the ALTER TABLE / CREATE TABLE IF NOT EXISTS patterns here are
    SQLite-flavored and this demo never targets another engine.

    Notes:
        Every table/column name and DDL fragment handed to `_ensure_column`
        below is a hardcoded literal. See the security note inside
        `_ensure_column` for why that has to stay true.
    """
    if not str(engine.url).startswith("sqlite"):
        return

    with engine.begin() as conn:
        existing_tables = _table_names()

        email_cols = _column_names("email_logs")
        if email_cols:
            _ensure_column(conn, "email_logs", "or_ref", "VARCHAR")
            _ensure_column(conn, "email_logs", "ft_ref", "VARCHAR")
            _ensure_column(conn, "email_logs", "doc_type", "TEXT")
            _ensure_column(conn, "email_logs", "to_addr", "TEXT")
            _ensure_column(conn, "email_logs", "cc_addr", "TEXT")

            conn.execute(text("""
                UPDATE email_logs
                SET or_ref = CASE
                    WHEN or_ref IS NULL AND reference LIKE 'OR_%' THEN reference
                    ELSE or_ref
                END
            """))
            conn.execute(text("""
                UPDATE email_logs
                SET ft_ref = CASE
                    WHEN ft_ref IS NULL AND reference LIKE 'FT%' THEN reference
                    ELSE ft_ref
                END
            """))
            conn.execute(text("""
                UPDATE email_logs
                SET doc_type = CASE
                    WHEN doc_type IS NULL AND ft_ref IS NOT NULL THEN 'FT'
                    WHEN doc_type IS NULL AND or_ref IS NOT NULL THEN 'OR'
                    WHEN doc_type IS NULL THEN 'other'
                    ELSE doc_type
                END
            """))

        or_cols = _column_names("orcamentos")
        if or_cols:
            _ensure_column(conn, "orcamentos", "last_activity", "DATETIME")
            _ensure_column(conn, "orcamentos", "last_from", "TEXT")
            _ensure_column(conn, "orcamentos", "days_no_reply", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "follow_up", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "ft_associada", "TEXT")
            _ensure_column(conn, "orcamentos", "notas", "TEXT")
            _ensure_column(conn, "orcamentos", "is_new", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "seen", "INTEGER DEFAULT 1")
            _ensure_column(conn, "orcamentos", "prioridade", "TEXT DEFAULT 'Média'")
            _ensure_column(conn, "orcamentos", "tags", "TEXT")
            _ensure_column(conn, "orcamentos", "motivo_perdido", "TEXT")
            _ensure_column(conn, "orcamentos", "score", "TEXT DEFAULT ''")
            _ensure_column(conn, "orcamentos", "hot_cliente", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "last_manual_save", "DATETIME")
            _ensure_column(conn, "orcamentos", "reviewed_at", "DATETIME")
            _ensure_column(conn, "orcamentos", "cliente_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "email_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "estado_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "ft_associada_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "notas_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "prioridade_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "tags_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "motivo_perdido_manual", "INTEGER DEFAULT 0")
            _ensure_column(conn, "orcamentos", "pdf_filename", "TEXT")
            _ensure_column(conn, "orcamentos", "valor", "REAL")
            _ensure_column(conn, "orcamentos", "valor_manual", "INTEGER DEFAULT 0")
            conn.execute(text("""
                UPDATE orcamentos
                SET is_new = 0
                WHERE is_new IS NULL
            """))
            conn.execute(text("""
                UPDATE orcamentos
                SET seen = CASE
                    WHEN is_new = 1 THEN 0
                    ELSE 1
                END
                WHERE seen IS NULL
            """))
            conn.execute(text("""
                UPDATE orcamentos
                SET prioridade = 'Média'
                WHERE prioridade IS NULL OR TRIM(prioridade) = ''
            """))
            conn.execute(text("""
                UPDATE orcamentos
                SET score = ''
                WHERE score IS NULL
            """))
            conn.execute(text("""
                UPDATE orcamentos
                SET hot_cliente = 0
                WHERE hot_cliente IS NULL
            """))

        supplier_cols = _column_names("nef_suppliers")
        if supplier_cols:
            _ensure_column(conn, "nef_suppliers", "nif", "TEXT")
            _ensure_column(conn, "nef_suppliers", "contacto", "TEXT")
            _ensure_column(conn, "nef_suppliers", "telefone", "TEXT")
            _ensure_column(conn, "nef_suppliers", "email", "TEXT")
            _ensure_column(conn, "nef_suppliers", "morada", "TEXT")
            _ensure_column(conn, "nef_suppliers", "notas", "TEXT")

        nef_doc_cols = _column_names("nef_documents")
        if nef_doc_cols:
            _ensure_column(conn, "nef_documents", "our_nef_ref", "TEXT")
            _ensure_column(conn, "nef_documents", "estado", "TEXT DEFAULT 'Pendente'")
            _ensure_column(conn, "nef_documents", "source_message_id", "TEXT")
            _ensure_column(conn, "nef_documents", "attachment_hash", "TEXT")
            _ensure_column(conn, "nef_documents", "email_from", "TEXT")
            _ensure_column(conn, "nef_documents", "email_subject", "TEXT")
            _ensure_column(conn, "nef_documents", "email_date", "TEXT")
            _ensure_column(conn, "nef_documents", "import_source", "TEXT")
            _ensure_column(conn, "nef_documents", "para_clientes", "TEXT")
            _ensure_column(conn, "nef_documents", "moradas_entrega", "TEXT")

            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS nef_destinatarios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    morada TEXT,
                    notas TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))

            conn.execute(text("""
                UPDATE nef_documents
                SET estado = 'Pendente'
                WHERE estado IS NULL OR TRIM(estado) = ''
            """))

        nef_item_cols = _column_names("nef_items")
        if nef_item_cols:
            _ensure_column(conn, "nef_items", "nossa_ref", "TEXT")

        if "nef_invoices" not in existing_tables:
            conn.execute(text("""
                CREATE TABLE nef_invoices (
                    id INTEGER PRIMARY KEY,
                    document_id INTEGER NOT NULL,
                    invoice_ref TEXT NOT NULL,
                    invoice_note TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(document_id) REFERENCES nef_documents(id)
                )
            """))
            conn.execute(text("""
                CREATE INDEX IF NOT EXISTS ix_nef_invoices_document_id
                ON nef_invoices(document_id)
            """))
            conn.execute(text("""
                CREATE INDEX IF NOT EXISTS ix_nef_invoices_invoice_ref
                ON nef_invoices(invoice_ref)
            """))

        if "nef_customer_notes" not in existing_tables:
            conn.execute(text("""
                CREATE TABLE nef_customer_notes (
                    id INTEGER PRIMARY KEY,
                    document_id INTEGER NOT NULL,
                    original_filename TEXT NOT NULL,
                    saved_filename TEXT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(document_id) REFERENCES nef_documents(id)
                )
            """))
            conn.execute(text("""
                CREATE INDEX IF NOT EXISTS ix_nef_customer_notes_document_id
                ON nef_customer_notes(document_id)
            """))

        if "orcamento_history" not in existing_tables:
            conn.execute(text("""
                CREATE TABLE orcamento_history (
                    id INTEGER PRIMARY KEY,
                    or_ref TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    details TEXT,
                    field_name TEXT,
                    old_value TEXT,
                    new_value TEXT,
                    source TEXT NOT NULL DEFAULT 'system',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_orcamento_history_or_ref
            ON orcamento_history(or_ref)
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_orcamento_history_event_type
            ON orcamento_history(event_type)
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_orcamento_history_created_at
            ON orcamento_history(created_at)
        """))

        if "push_subscriptions" not in existing_tables:
            conn.execute(text("""
                CREATE TABLE push_subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    endpoint TEXT NOT NULL UNIQUE,
                    p256dh TEXT NOT NULL,
                    auth TEXT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """))

        if "calendar_events" not in existing_tables:
            conn.execute(text("""
                CREATE TABLE calendar_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner TEXT NOT NULL DEFAULT 'geral',
                    title TEXT NOT NULL,
                    notes TEXT,
                    event_date TEXT,
                    event_time TEXT,
                    recurrence TEXT NOT NULL DEFAULT 'once',
                    repeat_value INTEGER DEFAULT 1,
                    repeat_unit TEXT DEFAULT 'days',
                    next_due TEXT,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_calendar_events_owner ON calendar_events(owner)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_calendar_events_next_due ON calendar_events(next_due)"))

        cal_cols = _column_names("calendar_events")
        if cal_cols:
            _ensure_column(conn, "calendar_events", "repeat_value", "INTEGER DEFAULT 1")
            _ensure_column(conn, "calendar_events", "repeat_unit", "TEXT DEFAULT 'days'")

        if "orcamento_tasks" not in existing_tables:
            conn.execute(text("""
                CREATE TABLE orcamento_tasks (
                    id INTEGER PRIMARY KEY,
                    or_ref TEXT NOT NULL,
                    title TEXT NOT NULL,
                    notes TEXT,
                    prioridade TEXT NOT NULL DEFAULT 'Média',
                    due_date DATETIME,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_orcamento_tasks_or_ref
            ON orcamento_tasks(or_ref)
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_orcamento_tasks_done
            ON orcamento_tasks(done)
        """))
