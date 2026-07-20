"""
================================================================================
MODULE: Orçamentos Router
================================================================================
Responsibility:
    Orçamento CRUD, tasks, history/timeline, PDF, export, and delete
    routes - moved verbatim from app/main.py.

Data flow:
    Frontend (dashboard/app.js) -> FastAPI router -> app.services.orcamento_service
    / app.orcamento_enhancements / app.excel_sync -> SQLAlchemy ORM -> SQLite
    (+ dados/orcamentos.xlsx mirror, dados/orc_pdfs on disk)

Depends on:
    - app.core.paths (ORC_PDFS_DIR)
    - app.database (get_db)
    - app.excel_sync (remove_orcamento_from_excel)
    - app.models (EmailLog, FaturaPendente, Orcamento, OrcamentoHistory,
      OrcamentoTask, OrFtLink)
    - app.orcamento_enhancements (add_history_event, auto_score,
      log_field_changes, normalize_prioridade, parse_iso_datetime,
      snapshot_orcamento, tags_to_list, utc_now)
    - app.services.orcamento_service (_apply_orcamento_manual_payload,
      _build_orcamentos_query, _export_orcamentos_to_excel,
      _normalize_or_estado, _serialize_orcamento_row, _serialize_task,
      _to_iso)

Exposes:
    GET /api/emails, GET /api/faturas_pendentes, POST /api/orcamentos,
    GET /api/orcamentos_abertos, POST /api/associar_ft,
    POST /api/definir_estado, POST /api/orcamentos/guardar[_lote],
    POST /api/orcamentos/marcar_visto|marcar_nao_lido, GET /api/cliente,
    GET /api/orcamentos/tags, GET /api/orcamentos/quick_preview,
    GET /api/orcamentos/{or_ref}/history|timeline|tasks,
    POST /api/orcamentos/{or_ref}/tasks,
    POST /api/orcamentos/tasks/{task_id}/toggle,
    DELETE /api/orcamentos/tasks/{task_id},
    POST/GET /api/orcamentos/{or_ref:path}/pdf,
    GET /api/orcamentos/duplicados, GET /api/orcamentos/export,
    DELETE /api/orcamentos/eliminar

There's no shared prefix across this domain (it mixes /api/emails,
/api/cliente, /api/associar_ft, /api/definir_estado, and
/api/orcamentos/*), so each route spells out its full literal path -
matching the original registration order, since Starlette resolves routes
in registration order and some of these literal paths (e.g.
/api/orcamentos/tags, /api/orcamentos/quick_preview) sit alongside
parametrized siblings (/api/orcamentos/{or_ref}/history,
/api/orcamentos/{or_ref:path}/pdf).

Two pre-existing bugs are preserved verbatim (see the plan / project
report), each flagged with a `# KNOWN BUG` comment instead of being fixed:
  1. api_orcamento_upload_pdf calls `re.sub(...)` but `re` is never
     imported anywhere in this codebase's route modules -> always raises
     NameError -> always 500s. Do NOT add `import re`.
  2. api_create_orcamento calls `export_to_excel(db)` (a SQLAlchemy
     Session) where the function expects a list of row dicts. This is
     worse than a silent no-op: SQLAlchemy's Session is iterable (it
     yields whatever objects are currently tracked in its identity map -
     here, just the freshly-committed+refreshed `orc`), so
     `pandas.DataFrame(db)` doesn't raise. It builds a 1-row/1-column
     frame from the ORM object's repr, export_to_excel's column-alignment
     step then overwrites every expected column with "" since none of
     them match, and the result - a single blank row - gets written over
     dados/orcamentos.xlsx, destroying whatever was there before. The
     `except Exception: pass` around it never actually fires. Verified by
     direct reproduction against this project's real models/session. Do
     NOT "fix" it to use `_export_orcamentos_to_excel(db)` like every
     other mutation route - preserve verbatim.

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import csv
import io
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.paths import ORC_PDFS_DIR
from app.database import get_db
from app.excel_sync import remove_orcamento_from_excel
from app.models import EmailLog, FaturaPendente, Orcamento, OrcamentoHistory, OrcamentoTask, OrFtLink
from app.orcamento_enhancements import (
    add_history_event,
    auto_score,
    log_field_changes,
    normalize_prioridade,
    parse_iso_datetime,
    snapshot_orcamento,
    tags_to_list,
    utc_now,
)
from app.services.orcamento_service import (
    _apply_orcamento_manual_payload,
    _build_orcamentos_query,
    _export_orcamentos_to_excel,
    _normalize_or_estado,
    _serialize_orcamento_row,
    _serialize_task,
    _to_iso,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/emails")
def api_emails(
    q: str = "",
    estado: str = "",
    prioridade: str = "",
    tag: str = "",
    quick: str = "",
    date_from: str = "",
    date_to: str = "",
    db: Session = Depends(get_db),
) -> List[dict]:
    """List orçamentos matching the given search/filter criteria.

    Called on the dashboard's main orçamentos list load and on every
    search/filter interaction (text search, estado/prioridade/tag
    dropdowns, quick filters, date range).

    Args:
        q: Free-text search across referencia/cliente/email/notas/estado/
            tags/prioridade/motivo_perdido.
        estado: Exact estado filter (e.g. "Ativo").
        prioridade: Exact prioridade filter, normalized before matching.
        tag: Substring match against the tags field.
        quick: Named quick-filter key ("novos", "sem_resposta",
            "por_rever", etc) - see `_build_orcamentos_query` for the
            full set.
        date_from: ISO date/datetime lower bound on `data_envio`.
        date_to: ISO date/datetime upper bound on `data_envio`.
        db: Injected DB session.

    Returns:
        Serialized orçamento rows (see `_serialize_orcamento_row`),
        newest `data_envio` first.
    """
    query = _build_orcamentos_query(
        db,
        q=q,
        estado=estado,
        prioridade=prioridade,
        tag=tag,
        quick=quick,
        date_from=date_from,
        date_to=date_to,
    )

    rows = query.order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc()).all()

    return [_serialize_orcamento_row(r) for r in rows]


@router.get("/api/faturas_pendentes")
def api_faturas_pendentes(db: Session = Depends(get_db)) -> List[dict]:
    """List invoices (FT) received by email that haven't been associated with an orçamento yet.

    Called on the dashboard's "pending invoices" panel load, to surface
    invoices awaiting manual association via `/api/associar_ft`.

    Args:
        db: Injected DB session.

    Returns:
        ft_ref, date (ISO string), from, to, subject, note - newest date
        first.
    """
    rows = db.query(FaturaPendente).order_by(
        FaturaPendente.date.desc().nullslast(),
        FaturaPendente.id.desc()
    ).all()
    return [
        {
            "ft_ref": r.ft_ref,
            "date": r.date.isoformat() if r.date else "",
            "from": r.from_addr or "",
            "to": r.to_addr or "",
            "subject": r.subject or "",
            "note": r.note or "",
        }
        for r in rows
    ]


@router.post("/api/orcamentos")
async def api_create_orcamento(request: Request, db: Session = Depends(get_db)) -> Any:
    """Manually create a new Orçamento entry.

    Called by the dashboard's "New orçamento" form submit handler.

    Accepts JSON: { referencia, cliente, email, data_envio, estado, notas, valor }
    referencia must be unique (e.g. "OR_2026/336").

    Returns:
        `{"ok": True, "row": <serialized Orcamento>}` on success.
        Otherwise `{"ok": False, "error": ...}` - 400 for invalid JSON or
        a missing referencia, 409 if referencia already exists, 500 on a
        DB error. See the module docstring's KNOWN BUG #2: this route
        also silently wipes dados/orcamentos.xlsx as a side effect of a
        pre-existing bug, which doesn't affect the HTTP response itself.
    """
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "Invalid JSON"}, status_code=400)

    referencia = (payload.get("referencia") or "").strip()
    if not referencia:
        return JSONResponse({"ok": False, "error": "referencia required"}, status_code=400)

    try:
        existing = db.query(Orcamento).filter(Orcamento.referencia == referencia).first()
        if existing:
            return JSONResponse({"ok": False, "error": f"{referencia} já existe"}, status_code=409)

        orc = Orcamento(referencia=referencia)
        orc.cliente = (payload.get("cliente") or "").strip() or None
        orc.email = (payload.get("email") or "").strip() or None
        orc.notas = (payload.get("notas") or "").strip() or None
        orc.estado = payload.get("estado") or "Ativo"
        orc.prioridade = normalize_prioridade(payload.get("prioridade") or "Média")
        orc.is_new = 1
        orc.seen = 0

        raw_data = payload.get("data_envio") or ""
        if raw_data:
            try:
                orc.data_envio = parse_iso_datetime(raw_data)
            except Exception:
                logger.warning("Failed to parse data_envio %r; falling back to now()", raw_data, exc_info=True)
        if not orc.data_envio:
            orc.data_envio = datetime.now(timezone.utc)

        raw_valor = payload.get("valor")
        if raw_valor not in (None, "", "null"):
            try:
                orc.valor = float(str(raw_valor).replace(",", "."))
                orc.valor_manual = 1
            except (TypeError, ValueError):
                pass

        db.add(orc)
        db.commit()
        db.refresh(orc)

        # KNOWN BUG: this calls the raw app.excel_sync.export_to_excel(db) with
        # a SQLAlchemy Session instead of a list of row dicts (see
        # _export_orcamentos_to_excel for the correct calling convention used
        # by every other mutation route). It does NOT raise: Session is
        # iterable over its identity map (just `orc` here after refresh()),
        # so pandas builds a 1-row frame from its repr, column-alignment
        # blanks every column, and dados/orcamentos.xlsx gets overwritten
        # with a single empty row, destroying existing data. The
        # try/except below never actually fires. Preserved verbatim, not
        # fixed - see the module docstring for the full explanation.
        from app.excel_sync import export_to_excel
        try:
            export_to_excel(db)
        except Exception:
            pass

        return JSONResponse({"ok": True, "row": _serialize_orcamento_row(orc)})
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.get("/api/orcamentos_abertos")
def api_orcamentos_abertos(db: Session = Depends(get_db)) -> List[dict]:
    """List open orçamentos (estado "Ativo" or "A confirmar") in compact form.

    Called by the dashboard's FT-association picker (`/api/associar_ft`
    UI) to populate the list of orçamentos an incoming invoice can be
    linked to.

    Args:
        db: Injected DB session.

    Returns:
        referencia, estado, email - newest `data_envio` first.
    """
    rows = (
        db.query(Orcamento)
        .filter(Orcamento.estado.in_(["Ativo", "A confirmar"]))
        .order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc())
        .all()
    )
    return [
        {
            "referencia": r.referencia,
            "estado": r.estado or "",
            "email": r.email or "",
        }
        for r in rows
    ]


@router.post("/api/associar_ft")
def api_associar_ft(ft_ref: str = Query(...), or_ref: str = Query(...), db: Session = Depends(get_db)) -> Any:
    """Manually associate an invoice (FT) reference with an orçamento, marking it Concluído.

    Called by the dashboard's manual FT-association action (dragging a
    pending invoice onto an orçamento, or picking one from a list). If the
    orçamento doesn't exist yet, we create it on the fly. Also removes the
    matching row from `FaturaPendente` since it's no longer pending, and
    logs the change to the orçamento's history/timeline.

    Args:
        ft_ref: Invoice reference to associate (required, non-blank).
        or_ref: Orçamento reference to associate it with (required,
            non-blank).
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. Otherwise `{"ok": False, "error": ...}`
        - 400 if either ref is blank, 500 on a DB error.
    """
    try:
        ft_ref = (ft_ref or "").strip()
        or_ref = (or_ref or "").strip()
        if not ft_ref or not or_ref:
            return JSONResponse({"ok": False, "error": "ft_ref e or_ref são obrigatórios"}, status_code=400)

        link = db.query(OrFtLink).filter(OrFtLink.or_ref == or_ref).first()
        if link:
            link.ft_ref = ft_ref
            link.mode = "manual"
        else:
            db.add(OrFtLink(or_ref=or_ref, ft_ref=ft_ref, mode="manual"))

        orc = db.query(Orcamento).filter(Orcamento.referencia == or_ref).first()
        if not orc:
            orc = Orcamento(referencia=or_ref)
            orc.seen = 0
            orc.is_new = 1
            db.add(orc)
            add_history_event(
                db,
                or_ref,
                event_type="orcamento_criado",
                title="Orçamento criado na associação manual de FT",
                details="Registo criado a partir de associação manual.",
                source="manual",
            )
        before = snapshot_orcamento(orc)

        orc.ft_associada = ft_ref
        orc.estado = "Concluído"
        orc.follow_up = 0
        orc.days_no_reply = 0
        orc.ft_associada_manual = 1
        orc.estado_manual = 1
        orc.last_manual_save = utc_now()
        orc.score = auto_score(orc)

        pend = db.query(FaturaPendente).filter(FaturaPendente.ft_ref == ft_ref).first()
        if pend:
            db.delete(pend)

        after = snapshot_orcamento(orc)
        log_field_changes(db, or_ref, before, after, source="manual")
        add_history_event(
            db,
            or_ref,
            event_type="ft_associada",
            title=f"FT associada: {ft_ref}",
            details="Associação manual concluída.",
            source="manual",
        )

        db.flush()
        _export_orcamentos_to_excel(db)
        db.commit()
        return {"ok": True}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/definir_estado")
def api_definir_estado(or_ref: str = Query(...), estado: str = Query(...), db: Session = Depends(get_db)) -> Any:
    """Manually set an orçamento's estado (Ativo/A confirmar/Concluído/Não comprado).

    Called by the dashboard's estado dropdown/status-change action on an
    orçamento row. If the new estado isn't "Concluído" and there's no
    associated FT, we remove any manually-created FT link, undoing a
    prior manual association.

    Args:
        or_ref: Orçamento referencia to update.
        estado: New estado; must be one of the valid values (see
            `_normalize_or_estado` / `VALID_ESTADOS`).
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. Otherwise `{"ok": False, "error": ...}`
        - 400 for an invalid estado, 404 if the orçamento isn't found,
        500 on a DB error.
    """
    try:
        estado_final = _normalize_or_estado(estado)
        if not estado_final:
            return JSONResponse({"ok": False, "error": "Estado inválido"}, status_code=400)

        orc = db.query(Orcamento).filter(Orcamento.referencia == or_ref).first()
        if not orc:
            return JSONResponse({"ok": False, "error": "Orçamento não encontrado"}, status_code=404)

        before = snapshot_orcamento(orc)
        orc.estado = estado_final
        orc.estado_manual = 1
        if estado_final in ["Concluído", "Não comprado"]:
            orc.follow_up = 0
            orc.days_no_reply = 0
        orc.last_manual_save = utc_now()
        orc.score = auto_score(orc)

        if estado_final != "Concluído" and not (orc.ft_associada or "").strip():
            link = db.query(OrFtLink).filter(OrFtLink.or_ref == or_ref).first()
            if link and (link.mode or "") == "manual":
                db.delete(link)

        after = snapshot_orcamento(orc)
        log_field_changes(db, or_ref, before, after, source="manual")
        add_history_event(
            db,
            or_ref,
            event_type="estado_alterado",
            title=f"Estado definido manualmente: {estado_final}",
            details="Alteração manual via dashboard.",
            source="manual",
        )

        db.flush()
        _export_orcamentos_to_excel(db)
        db.commit()
        return {"ok": True}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/orcamentos/guardar")
async def api_guardar_orcamento(request: Request, db: Session = Depends(get_db)) -> Any:
    """Save a full manual edit of an orçamento's fields.

    Called by the dashboard's orçamento detail-panel "Save" button.
    Delegates field normalization/history-logging to
    `_apply_orcamento_manual_payload`.

    Args:
        request: Raw JSON body; see `_apply_orcamento_manual_payload` for
            the accepted fields (referencia is required to locate the row).
        db: Injected DB session.

    Returns:
        `{"ok": True, "row": <serialized Orcamento>}` on success.
        Otherwise `{"ok": False, "error": ...}` - 400 if referencia is
        missing, 404 if not found, 500 on a DB error.
    """
    try:
        payload = await request.json()
        referencia = (payload.get("referencia") or "").strip()
        if not referencia:
            return JSONResponse({"ok": False, "error": "Referência é obrigatória"}, status_code=400)

        orc = db.query(Orcamento).filter(Orcamento.referencia == referencia).first()
        if not orc:
            return JSONResponse({"ok": False, "error": "Orçamento não encontrado"}, status_code=404)

        _apply_orcamento_manual_payload(db, orc, payload, mark_manual=True)

        db.flush()
        _export_orcamentos_to_excel(db)
        db.commit()
        return {"ok": True, "row": _serialize_orcamento_row(orc)}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/orcamentos/guardar_lote")
async def api_guardar_orcamento_lote(request: Request, db: Session = Depends(get_db)) -> Any:
    """Save manual edits for multiple orçamentos in a single request.

    Called by the dashboard's bulk-edit / multi-select save action. Rows
    with a missing referencia get silently skipped; rows whose referencia
    doesn't match an existing orçamento are collected in `missing` instead
    of failing the whole batch.

    Args:
        request: Raw JSON body: `{"rows": [...]}` or `{"orcamentos": [...]}`
            (either key works), each item shaped like the payload for
            `_apply_orcamento_manual_payload`.
        db: Injected DB session.

    Returns:
        `{"ok": True, "saved": int, "missing": [str, ...]}` on success
        (`missing` lists referencias that weren't found). Otherwise
        `{"ok": False, "error": ...}` - 400 if the rows list is
        empty/invalid, 404 if nothing was saved (every referencia
        missing), 500 on a DB error.
    """
    try:
        payload = await request.json()
        rows = payload.get("rows") or payload.get("orcamentos") or []
        if not isinstance(rows, list) or not rows:
            return JSONResponse({"ok": False, "error": "Lista de alterações vazia"}, status_code=400)

        saved = 0
        missing = []

        for item in rows:
            referencia = (item.get("referencia") or "").strip()
            if not referencia:
                continue

            orc = db.query(Orcamento).filter(Orcamento.referencia == referencia).first()
            if not orc:
                missing.append(referencia)
                continue

            _apply_orcamento_manual_payload(db, orc, item, mark_manual=True)
            saved += 1

        if saved == 0:
            return JSONResponse({"ok": False, "error": "Nenhum orçamento válido para guardar", "missing": missing}, status_code=404)

        db.flush()
        _export_orcamentos_to_excel(db)
        db.commit()
        return {"ok": True, "saved": saved, "missing": missing}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/orcamentos/marcar_visto")
def api_orcamento_marcar_visto(or_ref: str = Query(...), db: Session = Depends(get_db)) -> Any:
    """Mark an orçamento as seen/reviewed (clears the "new"/unread flags).

    Called by the dashboard when a user opens an orçamento's detail panel.
    A no-op commit-wise if the row was already seen - it only writes and
    logs history when something actually changes.

    Args:
        or_ref: Orçamento referencia to mark.
        db: Injected DB session.

    Returns:
        `{"ok": True, "referencia": str, "seen": int}` on success.
        Otherwise `{"ok": False, "error": ...}` - 400 if `or_ref` is
        blank, 404 if not found, 500 on a DB error.
    """
    try:
        ref = (or_ref or "").strip()
        if not ref:
            return JSONResponse({"ok": False, "error": "Referência inválida"}, status_code=400)

        orc = db.query(Orcamento).filter(Orcamento.referencia == ref).first()
        if not orc:
            return JSONResponse({"ok": False, "error": "Orçamento não encontrado"}, status_code=404)

        before = snapshot_orcamento(orc)
        changed = False
        if int(orc.is_new or 0) != 0:
            orc.is_new = 0
            changed = True
        if int(orc.seen or 0) != 1:
            orc.seen = 1
            changed = True
        if changed:
            orc.reviewed_at = utc_now()
            after = snapshot_orcamento(orc)
            log_field_changes(db, ref, before, after, source="ui")
            add_history_event(
                db,
                ref,
                event_type="visualizado",
                title="Orçamento marcado como lido",
                details="Foi aberto na dashboard.",
                source="ui",
            )
            db.commit()
        return {"ok": True, "referencia": ref, "seen": int(orc.seen or 0)}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/orcamentos/marcar_nao_lido")
def api_orcamento_marcar_nao_lido(or_ref: str = Query(...), db: Session = Depends(get_db)) -> Any:
    """Mark an orçamento as unread/new again, for manual re-review later.

    Called by the dashboard's "Mark as unread" action.

    Args:
        or_ref: Orçamento referencia to mark.
        db: Injected DB session.

    Returns:
        `{"ok": True, "referencia": str, "seen": 0}` on success. Otherwise
        `{"ok": False, "error": ...}` - 400 if `or_ref` is blank, 404 if
        not found, 500 on a DB error.
    """
    try:
        ref = (or_ref or "").strip()
        if not ref:
            return JSONResponse({"ok": False, "error": "Referência inválida"}, status_code=400)

        orc = db.query(Orcamento).filter(Orcamento.referencia == ref).first()
        if not orc:
            return JSONResponse({"ok": False, "error": "Orçamento não encontrado"}, status_code=404)

        before = snapshot_orcamento(orc)
        orc.seen = 0
        orc.is_new = 1
        after = snapshot_orcamento(orc)
        log_field_changes(db, ref, before, after, source="ui")
        add_history_event(
            db,
            ref,
            event_type="nao_lido",
            title="Orçamento marcado como não lido",
            details="Marcado manualmente para rever mais tarde.",
            source="ui",
        )
        db.commit()
        return {"ok": True, "referencia": ref, "seen": 0}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.get("/api/cliente")
def api_cliente(email: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Compute a per-client (by email) summary: totals by estado, conversion rate, and history.

    Called by the dashboard's client profile/history panel when viewing
    all orçamentos for a given email.

    Args:
        email: Client email to summarize (exact match, after stripping).
        db: Injected DB session.

    Returns:
        `{"total": int, "by_estado": {estado: count}, "conversao": int
        (rounded %), "historico": [{"referencia": str, "data_envio": str,
        "estado": str}, ...]}`, history newest first.
    """
    email = (email or "").strip()
    rows = (
        db.query(Orcamento)
        .filter(Orcamento.email == email)
        .order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc())
        .all()
    )

    by_estado = {}
    for r in rows:
        est = r.estado or "Ativo"
        by_estado[est] = by_estado.get(est, 0) + 1

    total = len(rows)
    concl = by_estado.get("Concluído", 0)
    conversao = round((concl / total) * 100) if total else 0

    return {
        "total": total,
        "by_estado": by_estado,
        "conversao": conversao,
        "historico": [
            {
                "referencia": r.referencia,
                "data_envio": r.data_envio.isoformat() if r.data_envio else "",
                "estado": r.estado or "Ativo",
            }
            for r in rows
        ],
    }


@router.get("/api/orcamentos/tags")
def api_orcamentos_tags(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """List every distinct tag used across all orçamentos, alphabetically, case-insensitive dedup.

    Called to populate the dashboard's tag filter dropdown/autocomplete.

    Args:
        db: Injected DB session.

    Returns:
        `{"ok": True, "tags": [str, ...]}`, deduplicated
        case-insensitively (whichever casing we see first wins) and
        sorted case-insensitively.
    """
    tags = []
    seen = set()
    rows = db.query(Orcamento.tags).all()
    for (raw,) in rows:
        for tag in tags_to_list(raw or ""):
            key = tag.lower()
            if key in seen:
                continue
            seen.add(key)
            tags.append(tag)
    return {"ok": True, "tags": sorted(tags, key=lambda item: item.lower())}


@router.get("/api/orcamentos/quick_preview")
def api_orcamentos_quick_preview(or_ref: str = Query(...), db: Session = Depends(get_db)) -> Any:
    """Fetch a lightweight preview of an orçamento plus its open tasks.

    Called by the dashboard's hover/quick-peek popover - a cheaper
    alternative to opening the full detail panel.

    Args:
        or_ref: Orçamento referencia to preview.
        db: Injected DB session.

    Returns:
        `{"ok": True, "orcamento": <serialized Orcamento>, "tasks":
        [<serialized OrcamentoTask>, ...]}` on success. If not found,
        `{"ok": False, "error": "Orçamento não encontrado"}` with a 404.
    """
    ref = (or_ref or "").strip()
    orc = db.query(Orcamento).filter(Orcamento.referencia == ref).first()
    if not orc:
        return JSONResponse({"ok": False, "error": "Orçamento não encontrado"}, status_code=404)
    tasks = (
        db.query(OrcamentoTask)
        .filter(OrcamentoTask.or_ref == ref)
        .order_by(OrcamentoTask.done.asc(), OrcamentoTask.due_date.asc().nullslast(), OrcamentoTask.id.desc())
        .all()
    )
    return {
        "ok": True,
        "orcamento": _serialize_orcamento_row(orc),
        "tasks": [_serialize_task(t) for t in tasks],
    }


@router.get("/api/orcamentos/{or_ref}/history")
def api_orcamento_history(or_ref: str, limit: int = 200, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """List raw audit-log history entries for an orçamento (field changes, state transitions, etc).

    Called by the dashboard's orçamento detail panel "History" tab.

    Args:
        or_ref: Orçamento referencia.
        limit: Max entries to return (clamped to [20, 1000]).
        db: Injected DB session.

    Returns:
        `{"ok": True, "items": [dict, ...]}`, newest first. Each item has
        id, or_ref, event_type, title, details, field_name, old_value,
        new_value, source, created_at.
    """
    ref = (or_ref or "").strip()
    rows = (
        db.query(OrcamentoHistory)
        .filter(OrcamentoHistory.or_ref == ref)
        .order_by(OrcamentoHistory.created_at.desc(), OrcamentoHistory.id.desc())
        .limit(max(20, min(int(limit or 200), 1000)))
        .all()
    )
    return {
        "ok": True,
        "items": [
            {
                "id": row.id,
                "or_ref": row.or_ref,
                "event_type": row.event_type,
                "title": row.title,
                "details": row.details or "",
                "field_name": row.field_name or "",
                "old_value": row.old_value or "",
                "new_value": row.new_value or "",
                "source": row.source or "",
                "created_at": _to_iso(row.created_at),
            }
            for row in rows
        ],
    }


@router.get("/api/orcamentos/{or_ref}/timeline")
def api_orcamento_timeline(or_ref: str, limit: int = 120, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Merge history, email, and task events into a single chronological timeline for an orçamento.

    Called by the dashboard's orçamento detail panel "Timeline" tab - a
    richer view than the raw "History" tab, mixing in inbound/outbound
    emails and task activity.

    Args:
        or_ref: Orçamento referencia.
        limit: Max events per source before merging (clamped to [20, 400]
            for history/emails; tasks are always capped at 50), and also
            the cap on the final merged/sorted list (clamped to [20, 600]).
        db: Injected DB session.

    Returns:
        `{"ok": True, "events": [dict, ...]}`, newest first. Each event
        has kind ("history"/"email"/"task"), event_type, title, details,
        at (ISO string), source.
    """
    ref = (or_ref or "").strip()
    history_rows = (
        db.query(OrcamentoHistory)
        .filter(OrcamentoHistory.or_ref == ref)
        .order_by(OrcamentoHistory.created_at.desc(), OrcamentoHistory.id.desc())
        .limit(max(20, min(int(limit or 120), 400)))
        .all()
    )
    email_rows = (
        db.query(EmailLog)
        .filter(EmailLog.or_ref == ref)
        .order_by(EmailLog.date.desc().nullslast(), EmailLog.id.desc())
        .limit(max(20, min(int(limit or 120), 400)))
        .all()
    )
    task_rows = (
        db.query(OrcamentoTask)
        .filter(OrcamentoTask.or_ref == ref)
        .order_by(OrcamentoTask.updated_at.desc().nullslast(), OrcamentoTask.id.desc())
        .limit(50)
        .all()
    )

    events = []
    for row in history_rows:
        events.append(
            {
                "kind": "history",
                "event_type": row.event_type,
                "title": row.title,
                "details": row.details or "",
                "at": _to_iso(row.created_at),
                "source": row.source or "",
            }
        )
    for msg in email_rows:
        inbound = (msg.direction or "").lower() == "inbound"
        events.append(
            {
                "kind": "email",
                "event_type": "email_recebido" if inbound else "orcamento_enviado",
                "title": "Email recebido" if inbound else "Email enviado",
                "details": (msg.subject or "").strip() or "(sem assunto)",
                "at": _to_iso(msg.date),
                "source": "email",
            }
        )
    for task in task_rows:
        events.append(
            {
                "kind": "task",
                "event_type": "tarefa_concluida" if int(task.done or 0) == 1 else "tarefa_registada",
                "title": f"Tarefa {'concluída' if int(task.done or 0) == 1 else 'ativa'}",
                "details": task.title or "",
                "at": _to_iso(task.updated_at or task.created_at),
                "source": "task",
            }
        )

    def _sort_key(item: dict) -> datetime:
        """Sort key: the parsed event timestamp, falling back to the Unix epoch if it's missing/unparseable."""
        parsed = parse_iso_datetime(item.get("at") or "")
        return parsed or datetime(1970, 1, 1, tzinfo=timezone.utc)

    events = sorted(events, key=_sort_key, reverse=True)
    return {"ok": True, "events": events[: max(20, min(int(limit or 120), 600))]}


@router.get("/api/orcamentos/{or_ref}/tasks")
def api_orcamento_tasks(or_ref: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """List tasks associated with an orçamento (open tasks first).

    Called by the dashboard's orçamento detail panel "Tasks" tab.

    Args:
        or_ref: Orçamento referencia.
        db: Injected DB session.

    Returns:
        `{"ok": True, "tasks": [<serialized OrcamentoTask>, ...]}`,
        ordered by done ascending (open first), then due_date ascending.
    """
    ref = (or_ref or "").strip()
    rows = (
        db.query(OrcamentoTask)
        .filter(OrcamentoTask.or_ref == ref)
        .order_by(OrcamentoTask.done.asc(), OrcamentoTask.due_date.asc().nullslast(), OrcamentoTask.id.desc())
        .all()
    )
    return {"ok": True, "tasks": [_serialize_task(row) for row in rows]}


@router.post("/api/orcamentos/{or_ref}/tasks")
async def api_orcamento_create_task(or_ref: str, request: Request, db: Session = Depends(get_db)) -> Any:
    """Create a new task associated with an orçamento.

    Called by the dashboard's "Add task" form on an orçamento's detail
    panel.

    Args:
        or_ref: Orçamento referencia to attach the task to.
        request: Raw JSON body: title (required), notes, prioridade
            (defaults to "Média"), due_date (ISO string, optional).
        db: Injected DB session.

    Returns:
        `{"ok": True, "task": <serialized OrcamentoTask>}` on success.
        Otherwise `{"ok": False, "error": ...}` - 400 if title is
        missing, 500 on a DB error.
    """
    try:
        ref = (or_ref or "").strip()
        payload = await request.json()
        title = str(payload.get("title") or "").strip()
        notes = str(payload.get("notes") or "").strip()
        prioridade = normalize_prioridade(str(payload.get("prioridade") or "Média"))
        due_date = parse_iso_datetime(str(payload.get("due_date") or ""))
        if not title:
            return JSONResponse({"ok": False, "error": "Título da tarefa é obrigatório"}, status_code=400)

        task = OrcamentoTask(
            or_ref=ref,
            title=title,
            notes=notes,
            prioridade=prioridade,
            due_date=due_date,
            done=0,
        )
        db.add(task)
        add_history_event(
            db,
            ref,
            event_type="tarefa_criada",
            title="Nova tarefa associada",
            details=title,
            source="manual",
        )
        db.commit()
        db.refresh(task)
        return {"ok": True, "task": _serialize_task(task)}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/orcamentos/tasks/{task_id}/toggle")
def api_orcamento_toggle_task(task_id: int, done: int = Query(1), db: Session = Depends(get_db)) -> Any:
    """Toggle a task's done/not-done state.

    Called by the dashboard's task checkbox in an orçamento's tasks list.

    Args:
        task_id: Primary key of the `OrcamentoTask`.
        done: 1 to mark done, anything else to mark not done. Defaults to 1.
        db: Injected DB session.

    Returns:
        `{"ok": True, "task": <serialized OrcamentoTask>}` on success. If
        not found, `{"ok": False, "error": "Tarefa não encontrada"}` with
        a 404, or `{"ok": False, "error": ...}` with a 500 on a DB error.
    """
    try:
        task = db.query(OrcamentoTask).filter(OrcamentoTask.id == task_id).first()
        if not task:
            return JSONResponse({"ok": False, "error": "Tarefa não encontrada"}, status_code=404)
        task.done = 1 if int(done or 0) == 1 else 0
        add_history_event(
            db,
            task.or_ref,
            event_type="tarefa_estado",
            title="Tarefa concluída" if task.done == 1 else "Tarefa reaberta",
            details=task.title or "",
            source="manual",
        )
        db.commit()
        return {"ok": True, "task": _serialize_task(task)}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.delete("/api/orcamentos/tasks/{task_id}")
def api_orcamento_delete_task(task_id: int, db: Session = Depends(get_db)) -> Any:
    """Delete a task associated with an orçamento.

    Called by the dashboard's "Remove task" action.

    Args:
        task_id: Primary key of the `OrcamentoTask`.
        db: Injected DB session.

    Returns:
        `{"ok": True}` on success. If not found, `{"ok": False, "error":
        "Tarefa não encontrada"}` with a 404, or `{"ok": False, "error":
        ...}` with a 500 on a DB error.
    """
    try:
        task = db.query(OrcamentoTask).filter(OrcamentoTask.id == task_id).first()
        if not task:
            return JSONResponse({"ok": False, "error": "Tarefa não encontrada"}, status_code=404)
        ref = task.or_ref
        title = task.title or ""
        db.delete(task)
        add_history_event(
            db,
            ref,
            event_type="tarefa_removida",
            title="Tarefa removida",
            details=title,
            source="manual",
        )
        db.commit()
        return {"ok": True}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.post("/api/orcamentos/{or_ref:path}/pdf")
async def api_orcamento_upload_pdf(or_ref: str, pdf: UploadFile = File(...), db: Session = Depends(get_db)) -> Any:
    """Attach an uploaded PDF to an orçamento.

    Called by the dashboard's "Upload PDF" form on an orçamento's detail
    panel. See the module docstring's KNOWN BUG #1: the `re.sub(...)` call
    a few lines below always raises `NameError` (`re` is never imported),
    so this route always returns a 500 in practice. Preserved verbatim,
    not fixed.

    Args:
        or_ref: Orçamento referencia (path converter, may contain slashes).
        pdf: Uploaded PDF file (multipart form field `pdf`).
        db: Injected DB session.

    Returns:
        `{"ok": True, "pdf_url": str}` in principle on success, but see
        KNOWN BUG #1 above - this path is currently unreachable. Otherwise
        `{"ok": False, "error": ...}` - 404 if the orçamento isn't found,
        500 for anything else (including the known NameError).
    """
    try:
        orc = db.query(Orcamento).filter(Orcamento.referencia == or_ref).first()
        if not orc:
            return JSONResponse({"ok": False, "error": "Orçamento não encontrado"}, status_code=404)
        # KNOWN BUG: `re` is never imported anywhere in this codebase's route
        # modules (it was already missing in the original monolithic
        # app/main.py). This line always raises NameError, which the
        # except/500 below turns into a 500 response. Preserved verbatim,
        # not fixed - do NOT add `import re`.
        safe_ref = re.sub(r"[^\w\-]", "_", or_ref)
        ext = Path(pdf.filename or "documento.pdf").suffix.lower() or ".pdf"
        filename = f"orc_{safe_ref}{ext}"
        file_path = ORC_PDFS_DIR / filename
        contents = await pdf.read()
        with open(file_path, "wb") as f:
            f.write(contents)
        orc.pdf_filename = filename
        db.commit()
        return {"ok": True, "pdf_url": f"/api/orcamentos/{or_ref}/pdf"}
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@router.get("/api/orcamentos/{or_ref:path}/pdf")
def api_orcamento_pdf(or_ref: str, download: bool = False, db: Session = Depends(get_db)) -> Any:
    """Serve an orçamento's attached PDF, inline or as a download.

    Called by the dashboard's PDF viewer/download link on an orçamento's
    detail panel.

    Args:
        or_ref: Orçamento referencia (path converter, may contain slashes).
        download: If True, sets `Content-Disposition: attachment` to force
            a download; otherwise `inline` so it's viewable in-browser.
        db: Injected DB session.

    Returns:
        The PDF. If the orçamento, its pdf_filename, or the on-disk file
        is missing, `{"ok": False, "error": ...}` with a 404.
    """
    orc = db.query(Orcamento).filter(Orcamento.referencia == or_ref).first()
    if not orc or not orc.pdf_filename:
        return JSONResponse({"ok": False, "error": "PDF não encontrado"}, status_code=404)
    file_path = ORC_PDFS_DIR / orc.pdf_filename
    if not file_path.exists():
        return JSONResponse({"ok": False, "error": "Ficheiro não encontrado no servidor"}, status_code=404)
    disposition = "attachment" if download else "inline"
    headers = {"Content-Disposition": f'{disposition}; filename="{orc.pdf_filename}"'}
    return FileResponse(str(file_path), media_type="application/pdf", headers=headers)


@router.get("/api/orcamentos/duplicados")
def api_orcamentos_duplicados(limit: int = 20, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Find groups of orçamentos sharing the same non-blank client email (candidate duplicates).

    Called by the dashboard's "Possible duplicates" panel.

    Args:
        limit: Max number of email groups to return (clamped to [1, 200]).
        db: Injected DB session.

    Returns:
        `{"ok": True, "items": [{"type": "email", "key": str, "total":
        int, "refs": [str, ...]}, ...]}`, groups sorted by total count
        descending; refs within each group are newest first.
    """
    groups = (
        db.query(Orcamento.email, func.count(Orcamento.id).label("total"))
        .filter(func.trim(func.coalesce(Orcamento.email, "")) != "")
        .group_by(Orcamento.email)
        .having(func.count(Orcamento.id) > 1)
        .order_by(func.count(Orcamento.id).desc())
        .limit(max(1, min(int(limit or 20), 200)))
        .all()
    )
    items = []
    for email, total in groups:
        refs = (
            db.query(Orcamento.referencia)
            .filter(Orcamento.email == email)
            .order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc())
            .all()
        )
        items.append(
            {
                "type": "email",
                "key": email or "",
                "total": int(total or 0),
                "refs": [ref for (ref,) in refs if ref],
            }
        )
    return {"ok": True, "items": items}


@router.get("/api/orcamentos/export")
def api_orcamentos_export(
    q: str = "",
    estado: str = "",
    prioridade: str = "",
    tag: str = "",
    quick: str = "",
    date_from: str = "",
    date_to: str = "",
    format: str = "csv",
    db: Session = Depends(get_db),
) -> Response:
    """Export filtered orçamentos as a downloadable CSV or XLSX file.

    Called by the dashboard's "Export" button, using the same filter
    criteria as `/api/emails`.

    Args:
        q, estado, prioridade, tag, quick, date_from, date_to: Same
            filter semantics as `api_emails` (delegates to the same
            `_build_orcamentos_query`).
        format: "csv" (default) or "xlsx". Anything else falls back to
            CSV.
        db: Injected DB session.

    Returns:
        A `text/csv` or `.xlsx` attachment named
        "orcamentos_filtrados.{csv|xlsx}" with columns Referência,
        Cliente, Email, Data Envio, Estado, FT Associada, Notas,
        Prioridade, Tags (comma-joined), Lido, Motivo Perdido, Score,
        Cliente Quente.
    """
    query = _build_orcamentos_query(
        db,
        q=q,
        estado=estado,
        prioridade=prioridade,
        tag=tag,
        quick=quick,
        date_from=date_from,
        date_to=date_to,
    )
    rows = query.order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc()).all()
    serialized = [_serialize_orcamento_row(r) for r in rows]

    if (format or "csv").lower() == "xlsx":
        import pandas as pd
        from io import BytesIO

        export_rows = [
            {
                "Referência": row["referencia"],
                "Cliente": row["cliente"],
                "Email": row["email"],
                "Data Envio": row["data_envio"],
                "Estado": row["estado"],
                "FT Associada": row["ft_associada"],
                "Notas": row["notas"],
                "Prioridade": row["prioridade"],
                "Tags": ", ".join(row["tags"] or []),
                "Lido": row["seen"],
                "Motivo Perdido": row["motivo_perdido"],
                "Score": row["score"],
                "Cliente Quente": row["hot_cliente"],
            }
            for row in serialized
        ]
        output_xlsx = BytesIO()
        pd.DataFrame(export_rows).to_excel(output_xlsx, index=False)
        return Response(
            content=output_xlsx.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="orcamentos_filtrados.xlsx"'},
        )

    output = io.StringIO()
    fieldnames = [
        "referencia",
        "cliente",
        "email",
        "data_envio",
        "estado",
        "ft_associada",
        "notas",
        "prioridade",
        "tags",
        "seen",
        "motivo_perdido",
        "score",
        "hot_cliente",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for row in serialized:
        writer.writerow(
            {
                "referencia": row["referencia"],
                "cliente": row["cliente"],
                "email": row["email"],
                "data_envio": row["data_envio"],
                "estado": row["estado"],
                "ft_associada": row["ft_associada"],
                "notas": row["notas"],
                "prioridade": row["prioridade"],
                "tags": ", ".join(row["tags"] or []),
                "seen": row["seen"],
                "motivo_perdido": row["motivo_perdido"],
                "score": row["score"],
                "hot_cliente": row["hot_cliente"],
            }
        )
    csv_data = output.getvalue()
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="orcamentos_filtrados.csv"'},
    )


@router.delete("/api/orcamentos/eliminar")
def api_eliminar_orcamento(or_ref: str = Query(...), db: Session = Depends(get_db)) -> JSONResponse:
    """Permanently delete an orçamento and its dependent tasks/history/FT-link, and mirror the deletion to Excel.

    Called by the dashboard's "Delete orçamento" action.

    Args:
        or_ref: Orçamento referencia to delete.
        db: Injected DB session.

    Returns:
        `{"ok": True, "referencia": str, "excel": <result of
        remove_orcamento_from_excel>}` on success. Otherwise `{"ok":
        False, "error": ...}` - 400 if `or_ref` is blank, 404 if not
        found, 500 (with an "Erro ao eliminar: " prefix) on failure.
    """
    try:
        ref = (or_ref or "").strip()
        if not ref:
            return JSONResponse({"ok": False, "error": "Referência inválida"}, status_code=400)

        orc = db.query(Orcamento).filter(Orcamento.referencia == ref).first()
        if not orc:
            return JSONResponse({"ok": False, "error": "Orçamento não encontrado"}, status_code=404)

        link = db.query(OrFtLink).filter(OrFtLink.or_ref == ref).first()
        if link:
            db.delete(link)

        db.query(OrcamentoTask).filter(OrcamentoTask.or_ref == ref).delete()
        db.query(OrcamentoHistory).filter(OrcamentoHistory.or_ref == ref).delete()
        db.delete(orc)
        db.commit()

        excel_result = remove_orcamento_from_excel(ref)

        return JSONResponse({
            "ok": True,
            "referencia": ref,
            "excel": excel_result,
        })
    except Exception as exc:
        db.rollback()
        return JSONResponse({"ok": False, "error": f"Erro ao eliminar: {str(exc)}"}, status_code=500)
