"""
================================================================================
MODULE: NEFs Router
================================================================================
Responsibility:
    NEF (supplier document) routes, prefix /api/nefs. Moved verbatim from
    app/main.py. Every route in this domain shares the /api/nefs prefix,
    so this router uses one. `api_nef_document_set_estado` keeps the
    manual SessionLocal()/try-finally pattern instead of `Depends(get_db)`
    because `api_nef_document_status` calls it directly as a plain Python
    function further down - same reasoning as api_crm_alerts in crm.py.

    The upload-preview/upload-auto handler intentionally keeps its stacked
    double @router.post(...) decorator on a single function, exactly like
    the original main.py did.

Data flow:
    Frontend (dashboard/app.js) -> FastAPI router -> app.services.nef_service
    / app.nef_sync -> SQLAlchemy ORM -> SQLite (+ dados/nef_uploads,
    dados/nef_tmp, dados/nef_customer_notes on disk)

Depends on:
    - app.core.paths (NEF_CUSTOMER_NOTES_DIR, NEF_TMP_DIR, NEF_UPLOADS_DIR)
    - app.database (SessionLocal, get_db)
    - app.models (NefCustomerNote, NefDestinatario, NefDocument,
      NefInvoice, NefItem, NefSupplier)
    - app.nef_sync (canonical_supplier_name)
    - app.services.nef_service (_create_nef_from_pdf, _find_existing_nef,
      _next_nef_ref, _nef_sync_state, _preferred_nef_ref, _run_nef_sync_bg)

Exposes:
    POST /api/nefs/sync, GET /api/nefs/sync/status, GET /api/nefs/kpis,
    GET /api/nefs/documents, GET /api/nefs/suppliers,
    GET/POST /api/nefs/suppliers/{id}[/documents],
    GET /api/nefs/documents/{id}[/download|/pdf],
    POST /api/nefs/upload-preview|upload-auto|upload-confirm,
    POST /api/nefs/documents/{id}/update|estado|status|invoices,
    DELETE /api/nefs/invoices/{id}, DELETE /api/nefs/documents/{id},
    GET/POST /api/nefs/documents/{id}/customer-notes,
    GET /api/nefs/destinatarios, POST /api/nefs/destinatarios/sync,
    GET /api/nefs/customer-notes/{id}/file,
    DELETE /api/nefs/customer-notes/{id}

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import json
import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.paths import NEF_CUSTOMER_NOTES_DIR, NEF_TMP_DIR, NEF_UPLOADS_DIR
from app.database import SessionLocal, get_db
from app.models import (
    NefCustomerNote,
    NefDestinatario,
    NefDocument,
    NefInvoice,
    NefItem,
    NefSupplier,
)
from app.nef_sync import canonical_supplier_name
from app.services.nef_service import (
    _create_nef_from_pdf,
    _find_existing_nef,
    _next_nef_ref,
    _nef_sync_state,
    _preferred_nef_ref,
    _run_nef_sync_bg,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/nefs")


@router.post("/sync")
def api_nefs_sync() -> JSONResponse:
    """Kick off a background NEF mailbox sync (IMAP fetch + PDF parse), non-blocking.

    Called by the dashboard's "Sync NEFs" button. Guarded by the
    module-level `_nef_sync_state["running"]` flag, so clicking it again
    while a sync is already in progress is a no-op that just reports back
    "already running" instead of starting a second concurrent sync.

    Returns:
        `{"ok": True, "started": bool, "message": str}`. `started` is
        False if a sync was already running.
    """
    if _nef_sync_state["running"]:
        return JSONResponse({"ok": True, "started": False, "message": "Sync já em curso..."})
    t = threading.Thread(target=_run_nef_sync_bg, daemon=True)
    t.start()
    return JSONResponse({"ok": True, "started": True, "message": "Sync iniciado em segundo plano"})


@router.get("/sync/status")
def api_nefs_sync_status() -> JSONResponse:
    """Report whether a NEF sync is currently running and what the last one produced.

    Polled by the dashboard frontend after triggering `/api/nefs/sync` to
    show progress/completion feedback.

    Returns:
        `{"running": bool, "last": dict | None}`, mirroring the
        module-level `_nef_sync_state` dict in nef_service.py.
    """
    return JSONResponse({
        "running": _nef_sync_state["running"],
        "last": _nef_sync_state["last"],
    })


@router.get("/kpis")
def api_nef_kpis(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Compute NEF (supplier document) KPIs for the dashboard's NEFs overview.

    Called on dashboard load / NEFs tab refresh.

    Args:
        db: Injected DB session.

    Returns:
        `{"total_docs": int, "total_suppliers": int, "pendentes": int,
        "concluidas": int, "total_value": float}`. `total_value` sums
        `total_amount` across all documents with a parseable numeric
        value - rows with a non-numeric/blank amount just get skipped.
    """
    total_docs = db.query(func.count(NefDocument.id)).scalar() or 0
    total_suppliers = db.query(func.count(NefSupplier.id)).scalar() or 0
    pendentes = db.query(func.count(NefDocument.id)).filter(
        or_(NefDocument.estado.is_(None), NefDocument.estado == "", NefDocument.estado == "Pendente")
    ).scalar() or 0
    concluidas = db.query(func.count(NefDocument.id)).filter(
        NefDocument.estado == "Concluída"
    ).scalar() or 0
    docs_with_value = db.query(NefDocument.total_amount).filter(
        NefDocument.total_amount.isnot(None),
        NefDocument.total_amount != ""
    ).all()
    total_value = 0.0
    for (v,) in docs_with_value:
        try:
            val = str(v or "").replace(",", ".").strip()
            if val:
                total_value += float(val)
        except Exception:
            pass
    return {
        "total_docs": total_docs,
        "total_suppliers": total_suppliers,
        "pendentes": pendentes,
        "concluidas": concluidas,
        "total_value": round(total_value, 2),
    }


@router.get("/documents")
def api_nef_all_documents(supplier_id: Optional[int] = None, db: Session = Depends(get_db)) -> List[dict]:
    """List every NEF document with its joined supplier name and invoice count.

    Called on the dashboard's NEFs/documents list view load.

    Args:
        supplier_id: Currently unused as a filter - it's accepted but never
            applied to the query, so the route returns all documents
            regardless.
        db: Injected DB session.

    Returns:
        One entry per document with id, supplier_id, supplier_name,
        original_filename, our_nef_ref, document_number, document_date,
        total_amount, customer_order_ref, para_clientes, moradas_entrega
        (parsed from JSON), estado, invoice_count.
    """
    q = db.query(NefDocument, NefSupplier).outerjoin(
        NefSupplier, NefDocument.supplier_id == NefSupplier.id
    )
    rows = q.order_by(NefDocument.id.desc()).all()
    result = []
    for d, s in rows:
        invoice_count = db.query(func.count(NefInvoice.id)).filter(
            NefInvoice.document_id == d.id
        ).scalar() or 0
        result.append({
            "id": d.id,
            "supplier_id": d.supplier_id,
            "supplier_name": s.name if s else "",
            "original_filename": d.original_filename or "",
            "our_nef_ref": getattr(d, "our_nef_ref", "") or "",
            "document_number": d.document_number or "",
            "document_date": d.document_date or "",
            "total_amount": d.total_amount or "",
            "customer_order_ref": d.customer_order_ref or "",
            "para_clientes": getattr(d, "para_clientes", "") or "",
            "moradas_entrega": json.loads(getattr(d, "moradas_entrega", None) or "[]"),
            "estado": d.estado or "Pendente",
            "invoice_count": invoice_count,
        })
    return result


@router.get("/suppliers")
def api_nef_suppliers(db: Session = Depends(get_db)) -> List[dict]:
    """List every NEF supplier with its document count.

    Called on the dashboard's NEFs/suppliers list view load.

    Args:
        db: Injected DB session.

    Returns:
        One entry per supplier, sorted by name, with id, name, nif,
        contacto, telefone, email, document_count.
    """
    rows = (
        db.query(
            NefSupplier.id,
            NefSupplier.name,
            NefSupplier.nif,
            NefSupplier.contacto,
            NefSupplier.telefone,
            NefSupplier.email,
            func.count(NefDocument.id).label("docs"),
        )
        .outerjoin(NefDocument, NefDocument.supplier_id == NefSupplier.id)
        .group_by(
            NefSupplier.id,
            NefSupplier.name,
            NefSupplier.nif,
            NefSupplier.contacto,
            NefSupplier.telefone,
            NefSupplier.email,
        )
        .order_by(func.lower(NefSupplier.name))
        .all()
    )
    return [
        {
            "id": r.id,
            "name": r.name,
            "nif": r.nif or "",
            "contacto": r.contacto or "",
            "telefone": r.telefone or "",
            "email": r.email or "",
            "document_count": int(r.docs or 0),
        }
        for r in rows
    ]


@router.get("/suppliers/{supplier_id}")
def api_nef_supplier_detail(supplier_id: int, db: Session = Depends(get_db)) -> Any:
    """Fetch full supplier details plus its document count.

    Called when opening a supplier's detail panel on the dashboard.

    Args:
        supplier_id: Primary key of the `NefSupplier`.
        db: Injected DB session.

    Returns:
        id, name, nif, contacto, telefone, email, morada, notas,
        document_count. If not found, `{"ok": False, "error": "Fornecedor
        não encontrado"}` with a 404.
    """
    s = db.query(NefSupplier).filter(NefSupplier.id == supplier_id).first()
    if not s:
        return JSONResponse({"ok": False, "error": "Fornecedor não encontrado"}, status_code=404)

    docs_count = db.query(func.count(NefDocument.id)).filter(NefDocument.supplier_id == supplier_id).scalar() or 0

    return {
        "id": s.id,
        "name": s.name,
        "nif": s.nif or "",
        "contacto": s.contacto or "",
        "telefone": s.telefone or "",
        "email": s.email or "",
        "morada": s.morada or "",
        "notas": s.notas or "",
        "document_count": int(docs_count),
    }


@router.post("/suppliers/{supplier_id}")
def api_nef_supplier_update(
    supplier_id: int,
    name: str = Query(""),
    nif: str = Query(""),
    contacto: str = Query(""),
    telefone: str = Query(""),
    email: str = Query(""),
    morada: str = Query(""),
    notas: str = Query(""),
    db: Session = Depends(get_db),
) -> Any:
    """Update a supplier's contact details.

    Called by the dashboard's supplier edit form submit handler. `name`
    only gets overwritten if it's non-blank - though blank does clear
    every other field, matching the original main.py behavior. Not a bug,
    just the existing semantics: absent/blank fields mean "clear this
    field".

    Args:
        supplier_id: Primary key of the `NefSupplier`.
        name: New name; left as-is if blank/whitespace.
        nif, contacto, telefone, email, morada, notas: New values, always
            applied (blank clears the field).
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. If not found, `{"ok": False, "error":
        "Fornecedor não encontrado"}` with a 404.
    """
    s = db.query(NefSupplier).filter(NefSupplier.id == supplier_id).first()
    if not s:
        return JSONResponse({"ok": False, "error": "Fornecedor não encontrado"}, status_code=404)

    if name.strip():
        s.name = name.strip()
    s.nif = nif.strip()
    s.contacto = contacto.strip()
    s.telefone = telefone.strip()
    s.email = email.strip()
    s.morada = morada.strip()
    s.notas = notas.strip()

    db.commit()
    return {"ok": True}


@router.get("/suppliers/{supplier_id}/documents")
def api_nef_supplier_documents(supplier_id: int, db: Session = Depends(get_db)) -> List[dict]:
    """List all NEF documents belonging to a given supplier.

    Called when opening a supplier's detail panel, to populate its
    documents tab.

    Args:
        supplier_id: Primary key of the `NefSupplier`.
        db: Injected DB session.

    Returns:
        One entry per document with id, original_filename, our_nef_ref,
        document_number, document_date, customer_order_ref, total_amount,
        estado.
    """
    rows = (
        db.query(NefDocument)
        .filter(NefDocument.supplier_id == supplier_id)
        .order_by(NefDocument.id.desc())
        .all()
    )
    return [
        {
            "id": d.id,
            "original_filename": d.original_filename,
            "our_nef_ref": getattr(d, "our_nef_ref", "") or "",
            "document_number": d.document_number or "",
            "document_date": d.document_date or "",
            "customer_order_ref": d.customer_order_ref or "",
            "total_amount": d.total_amount or "",
            "estado": d.estado or "Pendente",
        }
        for d in rows
    ]


@router.get("/documents/{document_id}")
def api_nef_document_detail(document_id: int, db: Session = Depends(get_db)) -> Any:
    """Fetch full document details: header fields, supplier, line items, and linked invoices.

    Called when opening a NEF document's detail panel on the dashboard.

    Args:
        document_id: Primary key of the `NefDocument`.
        db: Injected DB session.

    Returns:
        Document header fields plus a nested `supplier` dict, `items`
        list, `invoices` list, and pre-built `download_url`/`pdf_url`
        links. If not found, `{"ok": False, "error": "Documento não
        encontrado"}` with a 404.
    """
    d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
    if not d:
        return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)

    supplier = db.query(NefSupplier).filter(NefSupplier.id == d.supplier_id).first()
    items = db.query(NefItem).filter(NefItem.document_id == d.id).order_by(NefItem.id.asc()).all()
    invoices = db.query(NefInvoice).filter(NefInvoice.document_id == d.id).order_by(NefInvoice.id.asc()).all()

    return {
        "id": d.id,
        "supplier_id": d.supplier_id,
        "supplier_name": supplier.name if supplier else "",
        "supplier": {
            "id": supplier.id if supplier else None,
            "name": supplier.name if supplier else "",
            "nif": supplier.nif if supplier else "",
            "contacto": supplier.contacto if supplier else "",
            "telefone": supplier.telefone if supplier else "",
            "email": supplier.email if supplier else "",
            "morada": supplier.morada if supplier else "",
            "notas": supplier.notas if supplier else "",
        },
        "our_nef_ref": getattr(d, "our_nef_ref", "") or "",
        "original_filename": d.original_filename,
        "document_number": d.document_number or "",
        "document_date": d.document_date or "",
        "customer_order_ref": d.customer_order_ref or "",
        "total_amount": d.total_amount or "",
        "para_clientes": getattr(d, "para_clientes", "") or "",
        "moradas_entrega": json.loads(getattr(d, "moradas_entrega", None) or "[]"),
        "estado": d.estado or "Pendente",
        "download_url": f"/api/nefs/documents/{d.id}/download",
        "pdf_url": f"/api/nefs/documents/{d.id}/pdf",
        "items": [
            {
                "id": i.id,
                "ref": i.ref or "",
                "descricao": i.descricao or "",
                "quantidade": i.quantidade or "",
                "preco": i.preco or "",
                "valor": i.valor or "",
                "localizacao": i.localizacao or "",
            }
            for i in items
        ],
        "invoices": [
            {
                "id": inv.id,
                "invoice_ref": inv.invoice_ref or "",
                "invoice_note": inv.invoice_note or "",
            }
            for inv in invoices
        ],
    }


@router.get("/documents/{document_id}/download")
def api_nef_document_download(document_id: int, db: Session = Depends(get_db)) -> Any:
    """Serve a NEF document's PDF for inline viewing/download with the original filename.

    Called by the dashboard's document download/view link.

    Args:
        document_id: Primary key of the `NefDocument`.
        db: Injected DB session.

    Returns:
        The PDF, `Content-Disposition: inline` with the original filename.
        If the document or its on-disk file is missing, `{"ok": False,
        "error": ...}` with a 404.
    """
    d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
    if not d:
        return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)

    file_path = NEF_UPLOADS_DIR / d.saved_filename
    if not file_path.exists():
        return JSONResponse({"ok": False, "error": "PDF não encontrado"}, status_code=404)

    headers = {"Content-Disposition": f'inline; filename="{d.original_filename}"'}
    return FileResponse(
        str(file_path),
        media_type="application/pdf",
        headers=headers,
    )


@router.get("/documents/{document_id}/pdf")
def api_nef_document_pdf(document_id: int, db: Session = Depends(get_db)) -> Any:
    """Serve a NEF document's raw PDF bytes (used as the `pdf_url` embed source).

    Called by the dashboard's inline PDF viewer (`<iframe>`/PDF.js
    referencing `pdf_url` from `api_nef_document_detail`).

    Args:
        document_id: Primary key of the `NefDocument`.
        db: Injected DB session.

    Returns:
        The PDF. If the document or its on-disk file is missing,
        `{"ok": False, "error": ...}` with a 404.
    """
    d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
    if not d:
        return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)
    file_path = NEF_UPLOADS_DIR / d.saved_filename
    if not file_path.exists():
        return JSONResponse({"ok": False, "error": "PDF não encontrado"}, status_code=404)
    return FileResponse(str(file_path), media_type="application/pdf", filename=d.original_filename)


@router.post("/upload-preview")
@router.post("/upload-auto")
async def api_nef_upload_preview(pdf: UploadFile = File(...)) -> Any:
    """Parse an uploaded PDF and immediately create the NEF supplier/document from it.

    Mounted under two paths (`/upload-preview` and `/upload-auto`) so both
    the "preview a PDF drop" and "auto-create on drop" frontend flows hit
    the same handler - despite the "preview" name, this route always
    commits the created supplier/document to the DB. There's no separate
    non-committing preview step here.

    Args:
        pdf: The uploaded PDF file (multipart form field `pdf`).

    Returns:
        `{"ok": True, "auto_created": True, "supplier_id": int,
        "document_id": int, "supplier_name": str, "our_nef_ref": str,
        "document_number": str, "document_date": str, "total_amount": str}`
        on success. Otherwise `{"ok": False, "error": str}` - 400 if the
        upload is empty, 409 if a duplicate NEF is detected, 500 for
        anything else.
    """
    raw = await pdf.read()
    if not raw:
        return JSONResponse({"ok": False, "error": "PDF vazio"}, status_code=400)

    db = SessionLocal()
    try:
        supplier, document = _create_nef_from_pdf(db, pdf, raw)
        db.commit()
        return {
            "ok": True,
            "auto_created": True,
            "supplier_id": supplier.id,
            "document_id": document.id,
            "supplier_name": supplier.name,
            "our_nef_ref": document.our_nef_ref or "",
            "document_number": document.document_number or "",
            "document_date": document.document_date or "",
            "total_amount": document.total_amount or "",
        }
    except Exception as exc:
        db.rollback()
        msg = str(exc)
        code = 409 if "Já existe uma NEF" in msg else 500
        return JSONResponse({"ok": False, "error": msg}, status_code=code)
    finally:
        db.close()


@router.post("/upload-confirm")
async def api_nef_upload_confirm(
    upload_token: str = Form(...),
    our_nef_ref: str = Form(...),
    notes: str = Form(""),
) -> Any:
    """Finalize a previously-staged NEF upload (from a manual review/confirm flow) into a saved document.

    Called by the dashboard's manual NEF upload confirmation form, after a
    prior step wrote a `{token}.json` + temp PDF pair into
    `dados/nef_tmp/` (that staging step lives elsewhere - this route just
    consumes it). Any NEF reference parsed from the PDF itself always
    wins over the user-supplied `our_nef_ref`.

    Args:
        upload_token: Identifier of the staged upload; looks up
            `dados/nef_tmp/{upload_token}.json` and its referenced temp PDF.
        our_nef_ref: User-supplied NEF reference, only used as a fallback
            if the PDF didn't yield one.
        notes: Optional note text appended to the supplier's `notas` field.

    Returns:
        `{"ok": True, "supplier_id": int, "document_id": int,
        "supplier_name": str}` on success. Otherwise `{"ok": False,
        "error": str}` - 400 for an invalid token, 404 if the staged
        upload/PDF is missing, 409 on a detected duplicate, 500 for
        anything else.
    """
    token = (upload_token or "").strip()
    our_ref = (our_nef_ref or "").strip()

    if not token:
        return JSONResponse({"ok": False, "error": "Token inválido"}, status_code=400)

    # if the PDF already carries a valid NEF reference, that one always wins

    tmp_json_path = NEF_TMP_DIR / f"{token}.json"
    if not tmp_json_path.exists():
        return JSONResponse({"ok": False, "error": "Upload temporário não encontrado"}, status_code=404)

    with open(tmp_json_path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    tmp_pdf_path = NEF_TMP_DIR / payload.get("tmp_pdf_filename", "")
    if not tmp_pdf_path.exists():
        return JSONResponse({"ok": False, "error": "PDF temporário não encontrado"}, status_code=404)

    db = SessionLocal()
    try:
        supplier_name = (payload.get("supplier_name") or "Fornecedor não identificado").strip()
        supplier = db.query(NefSupplier).filter(func.lower(NefSupplier.name) == supplier_name.lower()).first()
        if not supplier:
            supplier = NefSupplier(name=supplier_name)
            db.add(supplier)
            db.flush()

        original_filename = payload.get("original_filename") or "documento.pdf"
        payload_ref = _preferred_nef_ref(payload, original_filename, payload.get("raw_text") or "")
        final_ref = payload_ref or our_ref or _next_nef_ref(db)
        attachment_hash = payload.get("attachment_hash") or ""
        existing = _find_existing_nef(db, original_filename, attachment_hash=attachment_hash, our_nef_ref=final_ref)
        if existing:
            return JSONResponse({"ok": False, "error": f"Já existe uma NEF com este ficheiro ou referência: {existing.original_filename}"}, status_code=409)

        ext = tmp_pdf_path.suffix or ".pdf"
        saved_filename = f"nef_{uuid4().hex}{ext}"
        final_pdf_path = NEF_UPLOADS_DIR / saved_filename
        tmp_pdf_path.replace(final_pdf_path)

        document = NefDocument(
            supplier_id=supplier.id,
            original_filename=original_filename,
            saved_filename=saved_filename,
            our_nef_ref=final_ref,
            document_number=payload_ref or payload.get("document_number") or final_ref,
            document_date=payload.get("document_date") or "",
            customer_order_ref=payload.get("customer_order_ref") or "",
            total_amount=payload.get("total_amount") or "",
            estado="Pendente",
            raw_text=payload.get("raw_text") or "",
            attachment_hash=attachment_hash,
            import_source="manual_confirm",
        )
        db.add(document)
        db.flush()

        for item in payload.get("items", []):
            db.add(
                NefItem(
                    document_id=document.id,
                    ref=item.get("ref") or "",
                    descricao=item.get("descricao") or "",
                    quantidade=item.get("quantidade") or "",
                    preco=item.get("preco") or "",
                    valor=item.get("valor") or "",
                    localizacao=item.get("localizacao") or "",
                )
            )

        if notes.strip():
            supplier.notas = (supplier.notas or "").strip()
            supplier.notas = (supplier.notas + "\n" + notes.strip()).strip() if supplier.notas else notes.strip()

        db.commit()

        try:
            tmp_json_path.unlink()
        except Exception:
            logger.warning("Failed to remove staged upload JSON %s", tmp_json_path, exc_info=True)

        return {
            "ok": True,
            "supplier_id": supplier.id,
            "document_id": document.id,
            "supplier_name": supplier.name,
        }
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    finally:
        db.close()


@router.post("/documents/{document_id}/update")
async def api_nef_document_update(document_id: int, request: Request, db: Session = Depends(get_db)) -> Any:
    """Update a NEF document's header fields and its linked supplier's contact details.

    Called by the dashboard's document edit form submit handler. Can also
    re-point the document at a different (existing or renamed) supplier if
    `supplier_name` in the payload doesn't match the current one. Also
    upserts any `moradas_entrega` entries into the `NefDestinatario`
    lookup table for future autocomplete.

    Args:
        document_id: Primary key of the `NefDocument`.
        request: Raw JSON body with optional fields: supplier_name,
            contacto, telefone, email, morada, nif, supplier_notes,
            our_nef_ref, document_number, document_date, total_amount,
            customer_order_ref, para_clientes, moradas_entrega (list of
            {nome, morada, notas}).
        db: Injected DB session.

    Returns:
        `{"ok": True, "supplier_id": int, "document_id": int}` on success.
        Otherwise `{"ok": False, "error": ...}` - 404 if not found, 500 on
        a DB error.
    """
    try:
        d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
        if not d:
            return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)
        supplier = db.query(NefSupplier).filter(NefSupplier.id == d.supplier_id).first()
        payload = await request.json()

        supplier_name = str(payload.get("supplier_name") or (supplier.name if supplier else "")).strip()
        if supplier_name and supplier and supplier_name.lower() != (supplier.name or "").lower():
            target = db.query(NefSupplier).filter(func.lower(NefSupplier.name) == supplier_name.lower()).first()
            if target:
                d.supplier_id = target.id
                supplier = target
            else:
                supplier.name = canonical_supplier_name(supplier_name, d.raw_text or "", (d.email_from or ""))

        if supplier:
            supplier.contacto = str(payload.get("contacto") or supplier.contacto or "").strip()
            supplier.telefone = str(payload.get("telefone") or supplier.telefone or "").strip()
            supplier.email = str(payload.get("email") or supplier.email or "").strip()
            supplier.morada = str(payload.get("morada") or supplier.morada or "").strip()
            supplier.nif = str(payload.get("nif") or supplier.nif or "").strip()
            supplier.notas = str(payload.get("supplier_notes") or supplier.notas or "").strip()

        d.our_nef_ref = str(payload.get("our_nef_ref") or d.our_nef_ref or "").strip()
        d.document_number = str(payload.get("document_number") or d.document_number or "").strip()
        d.document_date = str(payload.get("document_date") or d.document_date or "").strip()
        d.total_amount = str(payload.get("total_amount") or d.total_amount or "").strip()
        d.customer_order_ref = str(payload.get("customer_order_ref") or d.customer_order_ref or "").strip()
        if "para_clientes" in payload:
            d.para_clientes = str(payload.get("para_clientes") or "").strip()
        if "moradas_entrega" in payload:
            raw = payload.get("moradas_entrega")
            if isinstance(raw, list):
                d.moradas_entrega = json.dumps(raw, ensure_ascii=False)
            else:
                d.moradas_entrega = None

        # auto-save destinatarios to the lookup table
        if "moradas_entrega" in payload and isinstance(payload.get("moradas_entrega"), list):
            for entry in payload["moradas_entrega"]:
                nome = (entry.get("nome") or "").strip()
                morada = (entry.get("morada") or "").strip()
                notas = (entry.get("notas") or "").strip()
                if not nome:
                    continue
                exists = db.query(NefDestinatario).filter(
                    NefDestinatario.nome == nome,
                    NefDestinatario.morada == morada,
                ).first()
                if not exists:
                    db.add(NefDestinatario(nome=nome, morada=morada, notas=notas))
                elif notas and not (exists.notas or "").strip():
                    exists.notas = notas

        db.commit()
        return {"ok": True, "supplier_id": d.supplier_id, "document_id": d.id}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/documents/{document_id}/estado")
def api_nef_document_set_estado(document_id: int, estado: str = Query(...)) -> Any:
    """Set a NEF document's workflow state (e.g. "Pendente"/"Concluída").

    Keeps the manual `SessionLocal()`/try-finally pattern instead of
    `Depends(get_db)`, because `api_nef_document_status` below calls this
    function directly as a plain Python function, not over HTTP - a
    `Depends`-injected session can't be supplied by a direct call like
    that.

    Args:
        document_id: Primary key of the `NefDocument`.
        estado: New state string; blank/whitespace falls back to
            "Pendente".

    Returns:
        `{"ok": True}` on success. If not found, `{"ok": False, "error":
        "Documento não encontrado"}` with a 404.
    """
    db = SessionLocal()
    try:
        d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
        if not d:
            return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)

        estado_limpo = (estado or "").strip() or "Pendente"
        d.estado = estado_limpo
        db.commit()
        return {"ok": True}
    finally:
        db.close()


@router.post("/documents/{document_id}/invoices")
def api_nef_add_invoice(
    document_id: int,
    invoice_ref: str = Query(...),
    invoice_note: str = Query(""),
    db: Session = Depends(get_db),
) -> Any:
    """Attach a customer invoice reference to a NEF document.

    Called by the dashboard's "Add invoice" form on a document's detail
    panel.

    Args:
        document_id: Primary key of the `NefDocument`.
        invoice_ref: Invoice reference/number (required, non-blank).
        invoice_note: Optional free-text note.
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. Otherwise `{"ok": False, "error": ...}`
        - 404 if the document isn't found, 400 if `invoice_ref` is blank.
    """
    d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
    if not d:
        return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)

    ref = (invoice_ref or "").strip()
    if not ref:
        return JSONResponse({"ok": False, "error": "Fatura obrigatória"}, status_code=400)

    inv = NefInvoice(
        document_id=d.id,
        invoice_ref=ref,
        invoice_note=(invoice_note or "").strip(),
    )
    db.add(inv)
    db.commit()
    return {"ok": True}


@router.delete("/invoices/{invoice_id}")
def api_nef_delete_invoice(invoice_id: int, db: Session = Depends(get_db)) -> Any:
    """Delete a single invoice reference attached to a NEF document.

    Called by the dashboard's "Remove invoice" action.

    Args:
        invoice_id: Primary key of the `NefInvoice`.
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. If not found, `{"ok": False, "error":
        "Fatura não encontrada"}` with a 404.
    """
    inv = db.query(NefInvoice).filter(NefInvoice.id == invoice_id).first()
    if not inv:
        return JSONResponse({"ok": False, "error": "Fatura não encontrada"}, status_code=404)

    db.delete(inv)
    db.commit()
    return {"ok": True}


@router.delete("/documents/{document_id}")
def api_nef_delete_document(document_id: int, db: Session = Depends(get_db)) -> Any:
    """Permanently delete a NEF document, its items/invoices, and its on-disk PDF.

    Called by the dashboard's "Delete document" action.

    Args:
        document_id: Primary key of the `NefDocument`.
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. If not found, `{"ok": False, "error":
        "Documento não encontrado"}` with a 404. If the on-disk PDF fails
        to delete, the DB deletion still goes through - the file-unlink
        failure just gets swallowed.
    """
    d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
    if not d:
        return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)

    file_path = NEF_UPLOADS_DIR / d.saved_filename

    db.query(NefInvoice).filter(NefInvoice.document_id == d.id).delete()
    db.query(NefItem).filter(NefItem.document_id == d.id).delete()
    db.delete(d)
    db.commit()

    if file_path.exists():
        try:
            file_path.unlink()
        except Exception:
            logger.warning("Failed to remove NEF PDF file %s", file_path, exc_info=True)

    return {"ok": True}


@router.post("/documents/{document_id}/status")
def api_nef_document_status(document_id: int, estado: str = Query(""), status: str = Query("")) -> Any:
    """Alias for `/documents/{document_id}/estado` accepting either an `estado` or `status` query param.

    Called by frontend code paths that use the English `status` query
    param name instead of the Portuguese `estado` used elsewhere in this
    module - `status` wins if both are supplied.

    Args:
        document_id: Primary key of the `NefDocument`.
        estado: New state (Portuguese param name).
        status: New state (English param name); wins over `estado` if
            both are non-blank.

    Returns:
        Same as `api_nef_document_set_estado`.
    """
    final_estado = (status or estado or "Pendente").strip()
    return api_nef_document_set_estado(document_id, estado=final_estado)


# =========================
# Notas de cliente (NEF)
# =========================

@router.get("/documents/{document_id}/customer-notes")
def api_nef_customer_notes_list(document_id: int, db: Session = Depends(get_db)) -> List[dict]:
    """List customer note attachments (PDF/PNG/JPG) linked to a NEF document.

    Called when opening a document's "customer notes" tab on the
    dashboard.

    Args:
        document_id: Primary key of the `NefDocument`.
        db: Injected DB session.

    Returns:
        One entry per note with id, original_filename, created_at (ISO
        string or None), and a `url` to fetch the file.
    """
    notes = db.query(NefCustomerNote).filter(NefCustomerNote.document_id == document_id).order_by(NefCustomerNote.id.asc()).all()
    return [
        {
            "id": n.id,
            "original_filename": n.original_filename,
            "created_at": n.created_at.isoformat() if n.created_at else None,
            "url": f"/api/nefs/customer-notes/{n.id}/file",
        }
        for n in notes
    ]


@router.post("/documents/{document_id}/customer-notes")
async def api_nef_customer_notes_upload(document_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)) -> Any:
    """Upload a customer note attachment (PDF/PNG/JPG) for a NEF document.

    Called by the dashboard's customer-notes file upload widget.

    Args:
        document_id: Primary key of the `NefDocument` to attach to.
        file: Uploaded file (multipart form field `file`); only
            .pdf/.png/.jpg/.jpeg extensions are accepted.
        db: Injected DB session.

    Returns:
        `{"ok": True, "id": int, "original_filename": str, "url": str}`
        on success. Otherwise `{"ok": False, "error": ...}` - 404 if the
        document isn't found, 400 if the upload is empty or has an
        unsupported extension.
    """
    d = db.query(NefDocument).filter(NefDocument.id == document_id).first()
    if not d:
        return JSONResponse({"ok": False, "error": "Documento não encontrado"}, status_code=404)

    raw = await file.read()
    if not raw:
        return JSONResponse({"ok": False, "error": "Ficheiro vazio"}, status_code=400)

    orig_name = file.filename or "nota.pdf"
    ext = Path(orig_name).suffix.lower() or ".pdf"
    if ext not in {".pdf", ".png", ".jpg", ".jpeg"}:
        return JSONResponse({"ok": False, "error": "Apenas PDF, PNG ou JPG são suportados"}, status_code=400)

    saved_name = f"cn_{document_id}_{uuid4().hex}{ext}"
    dest = NEF_CUSTOMER_NOTES_DIR / saved_name
    dest.write_bytes(raw)

    note = NefCustomerNote(
        document_id=document_id,
        original_filename=orig_name,
        saved_filename=saved_name,
    )
    db.add(note)
    db.commit()
    db.refresh(note)

    return {
        "ok": True,
        "id": note.id,
        "original_filename": note.original_filename,
        "url": f"/api/nefs/customer-notes/{note.id}/file",
    }


@router.get("/destinatarios")
def api_nef_destinatarios_search(q: str = Query(default=""), db: Session = Depends(get_db)) -> List[dict]:
    """Return known destinatario records matching the query (for autocomplete).

    Called by the dashboard's delivery-address autocomplete field while
    the user types a recipient name.

    Args:
        q: Search term matched against `nome` (case-insensitive substring).
            Empty string returns the first 20 records unfiltered.
        db: Injected DB session.

    Returns:
        Up to 20 entries with id, nome, morada, notas, ordered
        alphabetically by nome.
    """
    query = db.query(NefDestinatario)
    term = (q or "").strip()
    if term:
        query = query.filter(NefDestinatario.nome.ilike(f"%{term}%"))
    rows = query.order_by(NefDestinatario.nome.asc()).limit(20).all()
    return [{"id": r.id, "nome": r.nome, "morada": r.morada or "", "notas": r.notas or ""} for r in rows]


@router.post("/destinatarios/sync")
async def api_nef_destinatarios_sync(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    """Upsert a list of destinatarios from a saved NEF.

    Called by the dashboard after saving a NEF document's
    `moradas_entrega`, to backfill/enrich the shared destinatarios lookup
    table used for autocomplete elsewhere.

    Accepts JSON: [{nome, morada, notas}, ...]. For each entry: if a
    record with the same nome+morada already exists, skip it (unless it's
    missing notas and this entry supplies them, in which case we fill
    notas in). If it's the same nome but a different morada, create a new
    record - a client can have multiple addresses.

    Args:
        request: Raw JSON body - a list of {nome, morada, notas} dicts.
        db: Injected DB session.

    Returns:
        `{"ok": True, "saved": int}` (count of records created or
        updated) on success. Otherwise `{"ok": False, "error": ...}` -
        400 for invalid/non-list JSON, 500 on a DB error.
    """
    try:
        entries = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "Invalid JSON"}, status_code=400)

    if not isinstance(entries, list):
        return JSONResponse({"ok": False, "error": "Expected list"}, status_code=400)

    try:
        saved = 0
        for entry in entries:
            nome = (entry.get("nome") or "").strip()
            morada = (entry.get("morada") or "").strip()
            notas = (entry.get("notas") or "").strip()
            if not nome:
                continue
            existing = db.query(NefDestinatario).filter(
                NefDestinatario.nome == nome,
                NefDestinatario.morada == morada,
            ).first()
            if existing:
                if notas and not (existing.notas or "").strip():
                    existing.notas = notas
                    saved += 1
            else:
                db.add(NefDestinatario(nome=nome, morada=morada, notas=notas))
                saved += 1
        db.commit()
        return JSONResponse({"ok": True, "saved": saved})
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.get("/customer-notes/{note_id}/file")
def api_nef_customer_note_file(note_id: int, db: Session = Depends(get_db)) -> Any:
    """Serve a customer note attachment's raw file bytes for inline viewing.

    Called by the dashboard's customer-notes viewer.

    Args:
        note_id: Primary key of the `NefCustomerNote`.
        db: Injected DB session.

    Returns:
        The file, with a media type inferred from its extension
        (application/pdf, or image/<ext> for png/jpg/jpeg). If the note
        or its on-disk file is missing, `{"ok": False, "error": ...}`
        with a 404.
    """
    note = db.query(NefCustomerNote).filter(NefCustomerNote.id == note_id).first()
    if not note:
        return JSONResponse({"ok": False, "error": "Nota não encontrada"}, status_code=404)

    file_path = NEF_CUSTOMER_NOTES_DIR / note.saved_filename
    if not file_path.exists():
        return JSONResponse({"ok": False, "error": "Ficheiro não encontrado"}, status_code=404)

    ext = Path(note.saved_filename).suffix.lower()
    media_type = "application/pdf" if ext == ".pdf" else f"image/{ext.lstrip('.')}"
    headers = {"Content-Disposition": f'inline; filename="{note.original_filename}"'}
    return FileResponse(str(file_path), media_type=media_type, headers=headers)


@router.delete("/customer-notes/{note_id}")
def api_nef_customer_note_delete(note_id: int, db: Session = Depends(get_db)) -> Any:
    """Delete a customer note attachment and its on-disk file.

    Called by the dashboard's "Remove note" action.

    Args:
        note_id: Primary key of the `NefCustomerNote`.
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. If not found, `{"ok": False, "error":
        "Nota não encontrada"}` with a 404. If the on-disk file fails to
        delete, the DB deletion still goes through - the file-unlink
        failure just gets swallowed.
    """
    note = db.query(NefCustomerNote).filter(NefCustomerNote.id == note_id).first()
    if not note:
        return JSONResponse({"ok": False, "error": "Nota não encontrada"}, status_code=404)

    file_path = NEF_CUSTOMER_NOTES_DIR / note.saved_filename
    db.delete(note)
    db.commit()

    if file_path.exists():
        try:
            file_path.unlink()
        except Exception:
            logger.warning("Failed to remove customer note file %s", file_path, exc_info=True)

    return {"ok": True}
