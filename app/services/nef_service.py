"""
================================================================================
MODULE: NEF Service
================================================================================
Responsibility:
    NEF (supplier document) business logic - supplier dedup/lookup,
    reference allocation, duplicate detection, PDF-driven document
    creation, and the guard that keeps the background IMAP sync from
    overlapping itself. Moved verbatim from app/main.py.

Data flow:
    app.routers.nefs -> this module -> app.nef_parser / app.pdf_text
    (PDF text extraction/parsing) -> SQLAlchemy ORM -> SQLite
    (+ dados/nef_uploads on disk); `_run_nef_sync_bg` also drives
    app.nef_sync.sync_nefs_from_imap in a background thread.

Depends on:
    - app.core.paths (NEF_UPLOADS_DIR)
    - app.database (SessionLocal)
    - app.models (NefDocument, NefSupplier)
    - app.nef_parser (parse_nef_text, normalize_nef_ref)
    - app.nef_sync (canonical_supplier_name, sync_nefs_from_imap)
    - app.pdf_text (pdf_to_text)

Exposes:
    _next_nef_ref, _get_or_create_supplier, _preferred_nef_ref,
    _find_existing_nef, _create_nef_from_pdf, _nef_sync_state,
    _run_nef_sync_bg

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.paths import NEF_UPLOADS_DIR
from app.database import SessionLocal
from app.models import NefDocument, NefSupplier
from app.nef_parser import parse_nef_text, normalize_nef_ref
from app.nef_sync import canonical_supplier_name, sync_nefs_from_imap
from app.pdf_text import pdf_to_text

logger = logging.getLogger(__name__)


def _next_nef_ref(db: Session) -> str:
    """Work out the next sequential "NEF {year}/{n}" reference for a manually created document.

    Args:
        db: DB session to scan existing refs from.

    Returns:
        e.g. "NEF 2026/42" - one past the highest existing sequence number
        for the hardcoded year "2026", or "NEF 2026/1" if none exist yet.

    Notes:
        The year is hardcoded to "2026" instead of derived from the
        current date - kept as-is from the original app/main.py since
        fixing it isn't in scope for this pass (no behavior changes here).
    """
    year = "2026"
    refs = db.query(NefDocument.our_nef_ref).filter(NefDocument.our_nef_ref.like(f"NEF {year}/%"))
    nums = []
    for (ref,) in refs.all():
        try:
            nums.append(int(str(ref).split("/")[-1]))
        except Exception:
            pass
    next_num = (max(nums) + 1) if nums else 1
    return f"NEF {year}/{next_num}"


def _get_or_create_supplier(db: Session, supplier_name: str, raw_text: str = "", sender: str = "") -> NefSupplier:
    """Find a supplier by case-insensitive name match, or create one if none exists.

    Uses an in-Python scan (`db.query(NefSupplier).all()` + a Python loop)
    instead of a case-insensitive SQL filter, probably to keep
    `canonical_supplier_name`'s normalization consistent - kept as-is. If
    two callers race to create the same new supplier at once, we catch the
    `db.flush()` failure, roll back the transaction, and re-query for the
    now-existing row before giving up and re-raising.

    Args:
        db: DB session.
        supplier_name: Raw supplier name candidate (before canonicalization).
        raw_text: Raw document text, passed through to
            `canonical_supplier_name` to help disambiguate/clean the name.
        sender: Email sender address, also passed through to
            `canonical_supplier_name`.

    Returns:
        The existing or newly created (flushed but not committed) supplier
        row.

    Raises:
        Exception: re-raises whatever `db.flush()` raised if a supplier
            with the canonical name still can't be found after the
            rollback - that means it's an unexpected DB error, not the
            race condition we're guarding against.
    """
    supplier_name = canonical_supplier_name(supplier_name, raw_text, sender)
    rows = db.query(NefSupplier).all()
    norm = supplier_name.strip().lower()
    for row in rows:
        if (row.name or "").strip().lower() == norm:
            return row
    supplier = NefSupplier(name=supplier_name)
    db.add(supplier)
    try:
        db.flush()
        return supplier
    except Exception:
        db.rollback()
        existing = db.query(NefSupplier).filter(func.lower(NefSupplier.name) == supplier_name.lower()).first()
        if existing:
            return existing
        raise




def _preferred_nef_ref(parsed: Dict[str, Any], *fallbacks: str) -> str:
    """Pick the first normalizable NEF reference from a parsed-PDF dict and fallback strings, in priority order.

    Args:
        parsed: Dict from `app.nef_parser.parse_nef_text`, checked first
            for "nef_ref" then "document_number".
        *fallbacks: More candidate strings tried in order after the parsed
            dict's fields (filename, a raw text snippet, etc).

    Returns:
        The first candidate that normalizes to a non-empty NEF reference
        via `normalize_nef_ref`, or "" if none of them do.
    """
    for value in [parsed.get("nef_ref"), parsed.get("document_number"), *fallbacks]:
        ref = normalize_nef_ref(str(value or ""))
        if ref:
            return ref
    return ""


def _find_existing_nef(db: Session, original_filename: str, attachment_hash: str = "", our_nef_ref: str = "") -> Optional[NefDocument]:
    """Look up an existing NEF document by attachment hash, filename, or our_nef_ref, in that priority order.

    Used both for detecting duplicate uploads (same file re-uploaded) and
    reference collisions (same NEF ref assigned twice) - stops at the
    first match it finds.

    Args:
        db: DB session.
        original_filename: Filename to match case-insensitively, checked
            second.
        attachment_hash: SHA-256 hash of the file bytes, checked first if
            non-blank - it's the most reliable duplicate signal.
        our_nef_ref: Our own NEF reference, checked last if non-blank.

    Returns:
        The first matching row, or None if none of the three signals hit.
    """
    original_filename = (original_filename or "").strip()
    if attachment_hash:
        row = db.query(NefDocument).filter(NefDocument.attachment_hash == attachment_hash).first()
        if row:
            return row
    if original_filename:
        row = db.query(NefDocument).filter(func.lower(NefDocument.original_filename) == original_filename.lower()).first()
        if row:
            return row
    if our_nef_ref:
        row = db.query(NefDocument).filter(NefDocument.our_nef_ref == our_nef_ref).first()
        if row:
            return row
    return None

def _create_nef_from_pdf(db: Session, uploaded: UploadFile, raw: bytes) -> Tuple[NefSupplier, NefDocument]:
    """Parse an uploaded NEF PDF, find/create its supplier, and create the document row.

    The central entry point for both `/upload-preview` and `/upload-auto`
    in app/routers/nefs.py. Pulls text out of the PDF, parses
    supplier/reference/date/amount fields from it, checks for duplicates
    against existing documents by content hash/filename/reference, writes
    the PDF to `NEF_UPLOADS_DIR` under a randomized filename, and flushes
    (doesn't commit) the new `NefDocument` row.

    Args:
        db: DB session - this function flushes it but doesn't commit, the
            caller is responsible for that.
        uploaded: The FastAPI `UploadFile` (we just use its `.filename`).
        raw: Raw PDF bytes already read from `uploaded`.

    Returns:
        The resolved supplier and the newly created (flushed) document
        row, as a tuple.

    Raises:
        ValueError: if a document with the same attachment hash, filename,
            or NEF reference already exists.
    """
    text = pdf_to_text(raw)
    parsed = parse_nef_text(text)
    supplier = _get_or_create_supplier(db, parsed.get("supplier_name") or "Fornecedor não identificado", text, uploaded.filename or "")

    filename = uploaded.filename or "documento.pdf"
    attachment_hash = __import__("hashlib").sha256(raw).hexdigest()
    parsed_ref = _preferred_nef_ref(parsed, filename, text[:800])
    existing = _find_existing_nef(db, filename, attachment_hash=attachment_hash, our_nef_ref=parsed_ref)
    if existing:
        raise ValueError(f"Já existe uma NEF com este ficheiro ou referência: {existing.original_filename}")

    our_ref = parsed_ref or _next_nef_ref(db)
    ext = Path(filename).suffix or ".pdf"
    saved_filename = f"nef_{uuid4().hex}{ext}"
    final_pdf_path = NEF_UPLOADS_DIR / saved_filename
    with open(final_pdf_path, "wb") as f:
        f.write(raw)

    document = NefDocument(
        supplier_id=supplier.id,
        original_filename=filename,
        saved_filename=saved_filename,
        our_nef_ref=our_ref,
        document_number=parsed_ref or parsed.get("document_number") or our_ref,
        document_date=parsed.get("document_date") or "",
        customer_order_ref=parsed.get("customer_order_ref") or "",
        total_amount=parsed.get("total_amount") or "",
        estado="Pendente",
        raw_text=text or "",
        attachment_hash=attachment_hash,
        import_source="manual_upload",
    )
    db.add(document)
    db.flush()
    return supplier, document


_nef_sync_state: Dict[str, Any] = {"running": False, "last": None}


def _run_nef_sync_bg() -> None:
    """Background-thread target that runs a full NEF IMAP sync and records the result in `_nef_sync_state`.

    Started as a daemon thread by `POST /api/nefs/sync` in
    app/routers/nefs.py - no route calls this directly. Uses its own
    `SessionLocal()` instead of `Depends(get_db)`, since there's no
    request context inside a background thread, and updates the
    module-level `_nef_sync_state` dict so `GET /api/nefs/sync/status` can
    report progress/results back to the frontend via polling.

    Returns:
        None. Side effects: mutates `_nef_sync_state["running"]` and
        `_nef_sync_state["last"]`, plus whatever `sync_nefs_from_imap`
        does to the DB/filesystem.
    """
    _nef_sync_state["running"] = True
    db = SessionLocal()
    try:
        result = sync_nefs_from_imap(db, NEF_UPLOADS_DIR)
        _nef_sync_state["last"] = result
    except Exception as exc:
        logger.exception("Background NEF sync failed")
        db.rollback()
        _nef_sync_state["last"] = {"ok": False, "error": str(exc)}
    finally:
        db.close()
        _nef_sync_state["running"] = False
