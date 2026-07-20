"""
================================================================================
MODULE: Orçamento Service
================================================================================
Responsibility:
    All the Orçamento business logic lives here - normalizing fields,
    serializing rows, building search/filter queries, applying
    manual-edit payloads, and mirroring everything back out to Excel.
    Moved verbatim from app/main.py. It's fully populated: this module
    carries every helper the orcamentos/crm routers need (constants,
    normalizers, serializers, the search/filter query builder, the
    manual-payload apply function, and the Excel export mirror).

Data flow:
    app.routers.orcamentos / app.routers.crm -> this module -> SQLAlchemy
    ORM (query building, field normalization) -> app.excel_sync
    (dados/orcamentos.xlsx mirror)

Depends on:
    - app.config (OUR_EMAILS)
    - app.excel_sync (export_to_excel)
    - app.models (FaturaPendente, Orcamento, OrcamentoTask, OrFtLink)
    - app.orcamento_enhancements (add_history_event, auto_score,
      log_field_changes, normalize_bool_int, normalize_motivo_perdido,
      normalize_prioridade, normalize_score, normalize_tags,
      parse_iso_datetime, snapshot_orcamento, suggest_followup,
      tags_to_list, utc_now)

Exposes:
    VALID_ESTADOS, VALID_PRIORIDADES, VALID_LOST_REASONS,
    _normalize_or_email, _normalize_or_estado, _normalize_or_ft,
    _normalize_or_notas, _normalize_or_prioridade, _normalize_or_tags,
    _normalize_or_score, _normalize_or_seen, _normalize_or_motivo_perdido,
    _to_iso, _email_is_ours, _serialize_task, _serialize_orcamento_row,
    _build_orcamentos_query, _apply_orcamento_manual_payload,
    _export_orcamentos_to_excel

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.config import OUR_EMAILS
from app.excel_sync import export_to_excel
from app.models import FaturaPendente, Orcamento, OrcamentoTask, OrFtLink
from app.orcamento_enhancements import (
    add_history_event,
    auto_score,
    log_field_changes,
    normalize_bool_int,
    normalize_motivo_perdido,
    normalize_prioridade,
    normalize_score,
    normalize_tags,
    parse_iso_datetime,
    snapshot_orcamento,
    suggest_followup,
    tags_to_list,
    utc_now,
)
from sqlalchemy import func, or_
from sqlalchemy.orm import Query, Session

VALID_ESTADOS = {"Ativo", "A confirmar", "Concluído", "Não comprado"}
VALID_PRIORIDADES = {"Alta", "Média", "Baixa"}
VALID_LOST_REASONS = {
    "preço",
    "sem resposta",
    "comprou à concorrência",
    "cancelado",
    "sem stock",
    "outro",
}


def _normalize_or_email(value: str) -> str:
    """Lowercase and strip an email address; blank input just gives back ""."""
    email = (value or "").strip().lower()
    if not email:
        return ""
    return email


def _normalize_or_estado(value: str) -> str:
    """Strip and return the value if it's a valid estado, otherwise ""."""
    txt = (value or "").strip()
    return txt if txt in VALID_ESTADOS else ""


def _normalize_or_ft(value: str) -> str:
    """Uppercase an FT reference and strip out any internal spaces."""
    return (value or "").strip().upper().replace(" ", "")


def _normalize_or_notas(value: str) -> str:
    """Coerce to a string and strip whitespace."""
    return str(value or "").strip()


def _normalize_or_prioridade(value: str) -> str:
    """Normalize a prioridade value, falling back to "Média" if it's blank."""
    return normalize_prioridade(value or "Média")


def _normalize_or_tags(value: str) -> str:
    """Normalize a raw tags string, delegating to `app.orcamento_enhancements.normalize_tags`."""
    return normalize_tags(value or "")


def _normalize_or_score(value: str) -> str:
    """Normalize a raw score value, delegating to `app.orcamento_enhancements.normalize_score`."""
    return normalize_score(value or "")


def _normalize_or_seen(value: Any, default: int = 1) -> int:
    """Coerce a "seen" flag to 0/1 via `normalize_bool_int`; defaults to 1 (seen) if unset."""
    return normalize_bool_int(value, default=default)


def _normalize_or_motivo_perdido(value: str) -> str:
    """Normalize a "lost reason" string.

    Delegates to `normalize_motivo_perdido` for the actual normalization.
    The `VALID_LOST_REASONS` membership check here is a no-op today - both
    branches return `txt` unchanged - kept as-is since it mirrors the
    original app/main.py logic and isn't a real bug, just dead branching
    left over from an earlier, stricter validation.

    Args:
        value: Raw lost-reason text.

    Returns:
        The normalized text, or "" if it's blank after normalization.
    """
    txt = normalize_motivo_perdido(value or "")
    if not txt:
        return ""
    low = txt.lower()
    if low in VALID_LOST_REASONS:
        return txt
    return txt


def _to_iso(dt: Optional[datetime]) -> str:
    """Format a datetime as ISO 8601, assuming UTC if it's naive; "" if it's None."""
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _email_is_ours(value: str) -> bool:
    """True if `value` contains one of our own configured outbound email addresses."""
    addr = (value or "").strip().lower()
    if not addr:
        return False
    for ours in OUR_EMAILS or []:
        if ours and ours.lower() in addr:
            return True
    return False


def _serialize_task(task: OrcamentoTask) -> Dict[str, Any]:
    """Turn an `OrcamentoTask` ORM row into the dict shape the tasks routes return.

    Args:
        task: The ORM row to serialize.

    Returns:
        A dict with id, or_ref, title, notes, prioridade, due_date (ISO
        string), done (0/1), created_at, updated_at (ISO strings).
    """
    return {
        "id": task.id,
        "or_ref": task.or_ref,
        "title": task.title or "",
        "notes": task.notes or "",
        "prioridade": task.prioridade or "Média",
        "due_date": _to_iso(task.due_date),
        "done": int(task.done or 0),
        "created_at": _to_iso(task.created_at),
        "updated_at": _to_iso(task.updated_at),
    }


def _serialize_orcamento_row(row: Orcamento) -> Dict[str, Any]:
    """Turn an `Orcamento` ORM row into the dict shape nearly every orçamentos route returns.

    This is the one canonical row shape used by /api/emails,
    /api/orcamentos/guardar, /api/orcamentos/quick_preview, and friends -
    kept in one place so every route stays in sync whenever a field gets
    added.

    Args:
        row: The ORM row to serialize.

    Returns:
        A dict with referencia, cliente, email, data_envio (ISO), estado,
        follow_up, days_no_reply, ft_associada, notas, is_new, seen,
        prioridade, tags (list), tags_text (raw string), motivo_perdido,
        score, hot_cliente, valor, has_pdf, pdf_url (or None),
        last_activity, last_manual_save, reviewed_at (ISO strings), and
        suggestion (from `suggest_followup`).
    """
    prioridade = normalize_prioridade(row.prioridade or "Média")
    score = normalize_score(row.score or "") or auto_score(row)
    tags = tags_to_list(row.tags or "")
    return {
        "referencia": row.referencia,
        "cliente": row.cliente or "",
        "email": row.email or "",
        "data_envio": _to_iso(row.data_envio),
        "estado": row.estado or "Ativo",
        "follow_up": int(row.follow_up or 0),
        "days_no_reply": int(row.days_no_reply or 0),
        "ft_associada": row.ft_associada or "",
        "notas": row.notas or "",
        "is_new": int(row.is_new or 0),
        "seen": int(row.seen or 0),
        "prioridade": prioridade,
        "tags": tags,
        "tags_text": row.tags or "",
        "motivo_perdido": row.motivo_perdido or "",
        "score": score,
        "hot_cliente": int(row.hot_cliente or 0),
        "valor": row.valor,
        "has_pdf": bool(row.pdf_filename),
        "pdf_url": f"/api/orcamentos/{row.referencia}/pdf" if row.pdf_filename else None,
        "last_activity": _to_iso(row.last_activity),
        "last_manual_save": _to_iso(row.last_manual_save),
        "reviewed_at": _to_iso(row.reviewed_at),
        "suggestion": suggest_followup(row),
    }


def _build_orcamentos_query(
    db: Session,
    q: str = "",
    estado: str = "",
    prioridade: str = "",
    tag: str = "",
    quick: str = "",
    date_from: str = "",
    date_to: str = "",
) -> Query:
    """Build a filtered SQLAlchemy query over `Orcamento` from the dashboard's search/filter params.

    Shared by `/api/emails` and `/api/orcamentos/export` so list and export
    views apply exactly the same filtering. Filters combine with AND;
    `quick` is a named shortcut that maps onto one of several preset
    filters (see the branches below), applied alongside whatever explicit
    filters were also passed.

    Args:
        db: DB session to build the query against.
        q: Free-text search across referencia/cliente/email/notas/estado/
            tags/prioridade/motivo_perdido (ILIKE, substring).
        estado: Exact estado filter.
        prioridade: Prioridade filter, normalized before comparing.
        tag: Substring match against the tags field.
        quick: Named quick-filter key - "novos", "ativos", "a confirmar",
            "concluídos", "não comprados", "sem resposta", "com notas",
            "prioridade alta", "por rever" (plus the usual ASCII/underscore
            variants of each).
        date_from: ISO date/datetime lower bound on `data_envio` (ignored
            if it can't be parsed).
        date_to: ISO date/datetime upper bound on `data_envio` (ignored
            if it can't be parsed).

    Returns:
        An unexecuted SQLAlchemy query with all applicable filters
        applied - the caller adds ordering/pagination and runs it.
    """
    query = db.query(Orcamento)

    if estado:
        query = query.filter(Orcamento.estado == estado)

    if prioridade:
        query = query.filter(Orcamento.prioridade == normalize_prioridade(prioridade))

    if tag.strip():
        query = query.filter(Orcamento.tags.ilike(f"%{tag.strip()}%"))

    quick_key = (quick or "").strip().lower()
    if quick_key in {"novos", "novo"}:
        query = query.filter(Orcamento.is_new == 1)
    elif quick_key in {"ativos", "ativo"}:
        query = query.filter(Orcamento.estado == "Ativo")
    elif quick_key in {"a confirmar", "confirmar"}:
        query = query.filter(Orcamento.estado == "A confirmar")
    elif quick_key in {"concluídos", "concluidos", "concluido"}:
        query = query.filter(Orcamento.estado == "Concluído")
    elif quick_key in {"não comprados", "nao comprados", "não comprado", "nao comprado"}:
        query = query.filter(Orcamento.estado == "Não comprado")
    elif quick_key in {"sem resposta", "sem_resposta"}:
        query = query.filter(or_(Orcamento.follow_up == 1, Orcamento.days_no_reply >= 3))
    elif quick_key in {"com notas", "com_notas"}:
        query = query.filter(func.trim(func.coalesce(Orcamento.notas, "")) != "")
    elif quick_key in {"prioridade alta", "prioridade_alta"}:
        query = query.filter(Orcamento.prioridade == "Alta")
    elif quick_key in {"por rever", "por_rever", "não lidos", "nao lidos"}:
        query = query.filter(Orcamento.seen == 0)

    if q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Orcamento.referencia.ilike(pattern),
                Orcamento.cliente.ilike(pattern),
                Orcamento.email.ilike(pattern),
                Orcamento.notas.ilike(pattern),
                Orcamento.estado.ilike(pattern),
                Orcamento.tags.ilike(pattern),
                Orcamento.prioridade.ilike(pattern),
                Orcamento.motivo_perdido.ilike(pattern),
            )
        )

    parsed_from = parse_iso_datetime(date_from)
    parsed_to = parse_iso_datetime(date_to)
    if parsed_from:
        query = query.filter(Orcamento.data_envio >= parsed_from)
    if parsed_to:
        query = query.filter(Orcamento.data_envio <= parsed_to)

    return query


def _apply_orcamento_manual_payload(db: Session, orc: Orcamento, payload: Dict[str, Any], mark_manual: bool = True) -> None:
    """Apply a manual-edit payload to an `Orcamento` row: normalize fields, sync the FT link, log history.

    Shared by `/api/orcamentos/guardar` and `/api/orcamentos/guardar_lote`
    (single vs batch save) so both go through the exact same normalization
    and audit-logging logic. Mutates `orc` in place - the caller handles
    `db.flush()`/`db.commit()`.

    Business rules encoded here:
      - Every field in `payload` gets normalized via the matching
        `_normalize_or_*` helper; fields not in `payload` fall back to the
        row's current value. So a partial-update payload only touches the
        keys it includes, but every field still gets re-normalized and
        re-written regardless.
      - Reaching a terminal estado ("Concluído"/"Não comprado") clears
        `follow_up`/`days_no_reply`.
      - If `ft_associada` is set, we upsert the `OrFtLink` row (mode
        "manual") and remove any matching `FaturaPendente` row since it's
        no longer pending. If `ft_associada` gets cleared and the existing
        link was manual, we delete the link.
      - Every call appends a "guardado_manual" history event and logs
        field-level diffs via `log_field_changes`.

    Args:
        db: DB session, used for `OrFtLink`/`FaturaPendente` lookups and
            for `add_history_event`/`log_field_changes` - not committed
            here.
        orc: The `Orcamento` row to update, mutated in place.
        payload: Raw dict of fields to apply - any subset of cliente,
            email, estado, ft_associada, notas, prioridade, tags,
            motivo_perdido, seen, hot_cliente, score, valor.
        mark_manual: If True (the default), sets the `*_manual` flag
            columns to 1 for every field this function can touch, marking
            them user-edited so they don't get overwritten by automated
            sync logic elsewhere.

    Returns:
        None. `orc` and the history/OrFtLink/FaturaPendente rows all get
        mutated in place on `db`.
    """
    referencia = (orc.referencia or "").strip()
    before = snapshot_orcamento(orc)
    cliente = (payload.get("cliente") if "cliente" in payload else orc.cliente or "")
    cliente = str(cliente or "").strip()
    email_src = payload.get("email") if "email" in payload else (orc.email or "")
    email = _normalize_or_email(email_src or "")
    estado_raw = payload.get("estado") if "estado" in payload else (orc.estado or "Ativo")
    estado_final = _normalize_or_estado(estado_raw) or (orc.estado or "Ativo")
    ft_src = payload.get("ft_associada") if "ft_associada" in payload else (orc.ft_associada or "")
    ft_associada = _normalize_or_ft(ft_src or "")
    notas_src = payload.get("notas") if "notas" in payload else (orc.notas or "")
    notas = _normalize_or_notas(notas_src or "")
    prioridade_src = payload.get("prioridade") if "prioridade" in payload else (orc.prioridade or "Média")
    prioridade = _normalize_or_prioridade(prioridade_src or "Média")
    tags_src = payload.get("tags") if "tags" in payload else (orc.tags or "")
    tags = _normalize_or_tags(tags_src or "")
    motivo_src = payload.get("motivo_perdido") if "motivo_perdido" in payload else (orc.motivo_perdido or "")
    motivo_perdido = _normalize_or_motivo_perdido(motivo_src or "")
    seen_src = payload.get("seen") if "seen" in payload else orc.seen
    seen = _normalize_or_seen(seen_src, default=1)
    hot_src = payload.get("hot_cliente") if "hot_cliente" in payload else orc.hot_cliente
    hot_cliente = normalize_bool_int(hot_src, default=int(orc.hot_cliente or 0))
    score_src = payload.get("score") if "score" in payload else (orc.score or "")
    score = _normalize_or_score(score_src or "")
    if "valor" in payload:
        try:
            valor_raw = payload.get("valor")
            orc.valor = float(str(valor_raw).replace(",", ".")) if valor_raw not in (None, "", "null") else None
        except (TypeError, ValueError):
            pass
        if mark_manual:
            orc.valor_manual = 1

    orc.cliente = cliente
    orc.email = email
    orc.estado = estado_final
    orc.ft_associada = ft_associada or None
    orc.notas = notas
    orc.prioridade = prioridade
    orc.tags = tags or None
    orc.seen = seen
    orc.is_new = 0 if seen == 1 else 1
    orc.motivo_perdido = motivo_perdido or None
    orc.hot_cliente = hot_cliente
    orc.score = score or auto_score(orc)
    orc.last_manual_save = utc_now()

    if mark_manual:
        orc.cliente_manual = 1
        orc.email_manual = 1
        orc.estado_manual = 1
        orc.ft_associada_manual = 1
        orc.notas_manual = 1
        orc.prioridade_manual = 1
        orc.tags_manual = 1
        orc.motivo_perdido_manual = 1

    if orc.estado in ["Concluído", "Não comprado"]:
        orc.follow_up = 0
        orc.days_no_reply = 0

    link = db.query(OrFtLink).filter(OrFtLink.or_ref == referencia).first()
    if ft_associada:
        if link:
            link.ft_ref = ft_associada
            link.mode = "manual"
        else:
            db.add(OrFtLink(or_ref=referencia, ft_ref=ft_associada, mode="manual"))

        pend = db.query(FaturaPendente).filter(FaturaPendente.ft_ref == ft_associada).first()
        if pend:
            db.delete(pend)
    elif link and (link.mode or "") == "manual":
        db.delete(link)

    after = snapshot_orcamento(orc)
    log_field_changes(db, referencia, before, after, source="manual")
    add_history_event(
        db,
        referencia,
        event_type="guardado_manual",
        title="Alterações guardadas manualmente",
        details="O utilizador guardou alterações na dashboard.",
        source="manual",
    )


def _export_orcamentos_to_excel(db: Session) -> None:
    """Re-export every `Orcamento` row into dados/orcamentos.xlsx (a full overwrite).

    Called after every mutation route commits, to keep the Excel mirror in
    sync with the DB. This is the *correct* way to call
    `app.excel_sync.export_to_excel` (a list of row dicts) - contrast with
    `api_create_orcamento` in app/routers/orcamentos.py, which has a
    known, intentionally-preserved bug where it calls `export_to_excel(db)`
    directly with a Session instead of going through this helper.

    Args:
        db: DB session to read all `Orcamento` rows from.

    Returns:
        None. Writes/overwrites dados/orcamentos.xlsx as a side effect.
    """
    rows = (
        db.query(Orcamento)
        .order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc())
        .all()
    )
    export_to_excel(
        [
            {
                "Referência": r.referencia or "",
                "Cliente": r.cliente or "",
                "Email": r.email or "",
                "Data Envio": r.data_envio.isoformat() if r.data_envio else "",
                "Estado": r.estado or "Ativo",
                "FT Associada": r.ft_associada or "",
                "Notas": r.notas or "",
                "Prioridade": r.prioridade or "Média",
                "Tags": r.tags or "",
                "Lido": int(r.seen or 0),
                "Motivo Perdido": r.motivo_perdido or "",
                "Score": r.score or "",
                "Cliente Quente": int(r.hot_cliente or 0),
                "Última gravação manual": r.last_manual_save.isoformat() if r.last_manual_save else "",
            }
            for r in rows
        ]
    )
