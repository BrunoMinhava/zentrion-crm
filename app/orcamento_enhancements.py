"""
================================================================================
MODULE: orcamento_enhancements
================================================================================
Responsibility:
    Shared helpers for the Orçamento (quote) business rules that sit on top
    of the raw ORM model: normalizing values (priority/score/tags), the
    manual-edit "lock flag" snapshot/diff pattern, logging audit-history
    events, and a couple of small heuristics (`suggest_followup`,
    `auto_score`) that surface next-action hints in the UI.

Data flow:
    app.routers (orçamento edit endpoints) -> app.orcamento_enhancements
    (normalize input, snapshot before/after, log_field_changes) -> writes
    OrcamentoHistory rows -> read back by the UI's activity timeline.

Depends on:
    - app.models (Orcamento, OrcamentoHistory)

Exposes:
    VALID_PRIORIDADES, VALID_SCORE, utc_now(), parse_iso_datetime(),
    normalize_prioridade(), normalize_score(), tags_to_list(),
    tags_to_storage(), normalize_tags(), normalize_motivo_perdido(),
    normalize_bool_int(), snapshot_orcamento(), add_history_event(),
    log_field_changes(), suggest_followup(), auto_score()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from app.models import Orcamento, OrcamentoHistory

logger = logging.getLogger(__name__)

VALID_PRIORIDADES = {"Alta", "Média", "Baixa"}
VALID_SCORE = {"Alta", "Média", "Baixa"}


def utc_now() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def parse_iso_datetime(value: str) -> Optional[datetime]:
    """Parse an ISO-8601 datetime string, tolerating a trailing 'Z' for UTC.

    Args:
        value: an ISO-8601 datetime string, or empty/None.

    Returns:
        Parsed datetime, or None if `value` is blank or not valid ISO-8601.
        Never raises.
    """
    txt = (value or "").strip()
    if not txt:
        return None
    try:
        return datetime.fromisoformat(txt.replace("Z", "+00:00"))
    except Exception:
        logger.warning("Could not parse ISO datetime string %r.", value)
        return None


def normalize_prioridade(value: str) -> str:
    """Normalize a free-form priority string to one of VALID_PRIORIDADES, falling back to 'Média'.

    Args:
        value: raw priority text (any case, e.g. "alta", "MEDIA").

    Returns:
        One of "Alta" / "Média" / "Baixa". Falls back to "Média" if the
        input doesn't match anything after capitalizing it (this also
        catches the plain-ASCII "Media" -> "Média" fix-up).
    """
    txt = (value or "").strip().capitalize()
    if txt == "Media":
        txt = "Média"
    return txt if txt in VALID_PRIORIDADES else "Média"


def normalize_score(value: str) -> str:
    """Normalize a free-form closing-score string to one of VALID_SCORE, or "" if it's not recognized.

    Args:
        value: raw score text (any case).

    Returns:
        One of "Alta" / "Média" / "Baixa", or "" if the input is blank or
        unrecognized. Unlike `normalize_prioridade`, there's no default here
        on purpose — "no score yet" is its own valid state, distinct from
        any of the three levels.
    """
    txt = (value or "").strip().capitalize()
    if txt == "Media":
        txt = "Média"
    return txt if txt in VALID_SCORE else ""


def _clean_tag(value: str) -> str:
    """Collapse internal whitespace and strip a single tag string."""
    return " ".join(str(value or "").strip().split())


def tags_to_list(tags_raw: str) -> List[str]:
    """Parse a comma/semicolon-separated tags string into a deduplicated list.

    Args:
        tags_raw: raw tags string, e.g. "Urgente; Cliente VIP, urgente".

    Returns:
        List of cleaned tag strings in first-seen order, with
        case-insensitive duplicates removed — so "urgente" and "Urgente"
        collapse into one entry, keeping whichever spelling showed up first.
    """
    raw = str(tags_raw or "").replace(";", ",")
    out: List[str] = []
    seen = set()
    for part in raw.split(","):
        t = _clean_tag(part)
        key = t.lower()
        if not t or key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def tags_to_storage(values: Iterable[str]) -> str:
    """Join an iterable of tag strings back into the canonical ", "-joined storage format."""
    return ", ".join(tags_to_list(", ".join(values or [])))


def normalize_tags(value: str) -> str:
    """Round-trip a raw tags string through parse-then-dedup to get its canonical storage form."""
    return tags_to_storage(tags_to_list(value))


def normalize_motivo_perdido(value: str) -> str:
    """Strip a free-form "lost reason" string — no other normalization applied."""
    return str(value or "").strip()


def normalize_bool_int(value: object, default: int = 0) -> int:
    """Coerce a loosely-typed truthy value (bool, int, or common yes/no strings) to 0 or 1.

    Args:
        value: a bool, or a string like "1"/"true"/"sim"/"yes"/"y" (truthy)
            or "0"/"false"/"nao"/"não"/"no"/"n" (falsy). Anything else falls
            back to `default`.
        default: value to return when `value` is None or unrecognized.
            Defaults to 0.

    Returns:
        0 or 1 (or `default` if it's something other than 0/1, though
        callers always pass 0 or 1 anyway).
    """
    if value is None:
        return int(default)
    if isinstance(value, bool):
        return 1 if value else 0
    txt = str(value).strip().lower()
    if txt in {"1", "true", "sim", "yes", "y"}:
        return 1
    if txt in {"0", "false", "nao", "não", "no", "n"}:
        return 0
    return int(default)


def snapshot_orcamento(orc: Orcamento) -> Dict[str, str]:
    """Capture a normalized, string-only snapshot of an Orcamento's user-editable fields.

    This is the "before" half of how we track manual edits: a caller takes
    a snapshot before applying an update, applies it, takes another
    snapshot, and diffs the two with `log_field_changes` to build a
    human-readable audit trail. We do it this way instead of leaning on
    SQLAlchemy's own dirty-state tracking, which doesn't survive across the
    request boundary cleanly enough for what we need here.

    Args:
        orc: the Orcamento instance to snapshot.

    Returns:
        Dict of field name -> normalized string value, covering exactly the
        fields tracked by `log_field_changes`'s `labels` map.
    """
    return {
        "cliente": str(orc.cliente or "").strip(),
        "email": str(orc.email or "").strip(),
        "estado": str(orc.estado or "Ativo").strip(),
        "ft_associada": str(orc.ft_associada or "").strip(),
        "notas": str(orc.notas or "").strip(),
        "prioridade": normalize_prioridade(orc.prioridade or "Média"),
        "tags": normalize_tags(orc.tags or ""),
        "motivo_perdido": normalize_motivo_perdido(orc.motivo_perdido or ""),
        "score": normalize_score(orc.score or ""),
        "hot_cliente": str(int(orc.hot_cliente or 0)),
        "seen": str(int(orc.seen or 0)),
    }


def add_history_event(
    db: Session,
    or_ref: str,
    event_type: str,
    title: str,
    details: str = "",
    field_name: str = "",
    old_value: str = "",
    new_value: str = "",
    source: str = "system",
) -> None:
    """Add one OrcamentoHistory row to the session — doesn't commit, that's on the caller.

    Args:
        db: active SQLAlchemy session; the new row gets added but the
            caller is responsible for committing.
        or_ref: the orçamento reference this event belongs to. If it's
            blank, the call is quietly skipped — no orphaned history rows.
        event_type: short machine-readable event category, e.g.
            "estado_alterado" or "campo_alterado".
        title: short human-readable summary shown in the UI timeline.
        details: optional longer description, e.g. "Old -> New".
        field_name: optional name of the field that changed, if applicable.
        old_value: optional previous value (stringified).
        new_value: optional new value (stringified).
        source: who/what triggered the event — "system" (default) or
            "manual" for user-driven edits.
    """
    ref = (or_ref or "").strip()
    if not ref:
        return
    db.add(
        OrcamentoHistory(
            or_ref=ref,
            event_type=(event_type or "evento").strip(),
            title=(title or "Evento").strip(),
            details=(details or "").strip(),
            field_name=(field_name or "").strip(),
            old_value=str(old_value or "").strip(),
            new_value=str(new_value or "").strip(),
            source=(source or "system").strip(),
        )
    )


def log_field_changes(db: Session, or_ref: str, before: Dict[str, str], after: Dict[str, str], source: str = "manual") -> None:
    """Diff two `snapshot_orcamento()` results and log one history event per field that actually changed.

    This is the second half of the manual-edit lock-flag pattern: after an
    update goes through, the caller hands over the before- and after-update
    snapshots, and we record a readable history entry (e.g. "Prioridade
    atualizado") for every field whose normalized value genuinely differs.
    That way the UI's activity timeline reflects real user intent, instead
    of logging a change every time a form gets submitted regardless of
    whether anything actually moved.

    `estado` changes get their own event_type ("estado_alterado") separate
    from everything else ("campo_alterado"), since state transitions are
    the highest-signal events in a quote's life and get shown differently
    in the UI.

    Args:
        db: active SQLAlchemy session (events are added, not committed).
        or_ref: the orçamento reference these changes belong to.
        before: snapshot captured before the update (see `snapshot_orcamento`).
        after: snapshot captured after the update.
        source: who/what made the change — "manual" (default, i.e. a user
            edit) or "system" for automated syncs.
    """
    labels = {
        "cliente": "Cliente",
        "email": "Email",
        "estado": "Estado",
        "ft_associada": "FT Associada",
        "notas": "Notas",
        "prioridade": "Prioridade",
        "tags": "Tags",
        "motivo_perdido": "Motivo de perdido",
        "score": "Score de fecho",
        "hot_cliente": "Cliente quente",
        "seen": "Leitura",
    }
    for field, label in labels.items():
        old_val = str(before.get(field, "") or "").strip()
        new_val = str(after.get(field, "") or "").strip()
        if old_val == new_val:
            continue
        if field == "estado":
            add_history_event(
                db,
                or_ref,
                event_type="estado_alterado",
                title=f"Estado alterado para {new_val or '—'}",
                details=f"{old_val or '—'} -> {new_val or '—'}",
                field_name=field,
                old_value=old_val,
                new_value=new_val,
                source=source,
            )
            continue
        add_history_event(
            db,
            or_ref,
            event_type="campo_alterado",
            title=f"{label} atualizado",
            details=f"{old_val or '—'} -> {new_val or '—'}",
            field_name=field,
            old_value=old_val,
            new_value=new_val,
            source=source,
        )


def suggest_followup(orc: Orcamento) -> str:
    """Produce a short next-action suggestion for an Orcamento, based on its state and how stale it is.

    Args:
        orc: the Orcamento to evaluate.

    Returns:
        A short Portuguese-language suggestion string for the UI (e.g.
        "Novo orçamento por rever." or "Sem resposta há 5 dias. Sugerido:
        ligar amanhã."). Checked in this order: new/unreviewed, then
        closed/won, then closed/lost, then overdue follow-up, then stale
        (>=7 days), then a default "wait and check back" message.
    """
    estado = (orc.estado or "Ativo").strip()
    days = int(orc.days_no_reply or 0)
    follow_up = int(orc.follow_up or 0)
    if int(orc.is_new or 0) == 1:
        return "Novo orçamento por rever."
    if estado == "Concluído":
        return "Fechado. Confirmar satisfação e pós-venda."
    if estado == "Não comprado":
        return "Registar motivo e agendar nova reativação."
    if follow_up == 1 and days >= 3:
        return f"Sem resposta há {days} dias. Sugerido: ligar amanhã."
    if days >= 7:
        return f"Cliente sem retorno há {days} dias. Sugerido: reenviar orçamento."
    return "Aguardar resposta e rever em 2 dias."


def auto_score(orc: Orcamento) -> str:
    """Derive a rough closing-likelihood score ("Alta"/"Média"/"Baixa") from state, priority, and staleness.

    This is a simple, easy-to-explain heuristic (not ML) meant to give the
    UI a default score the user can override — a closed-won deal is always
    "Alta", a closed-lost deal is always "Baixa", a high-priority deal
    that's still fresh (<= 5 days) is "Alta", anything gone quiet for 10+
    days is "Baixa", and everything else just defaults to "Média".

    Args:
        orc: the Orcamento to evaluate.

    Returns:
        "Alta", "Média", or "Baixa".
    """
    estado = (orc.estado or "Ativo").strip()
    prioridade = normalize_prioridade(orc.prioridade or "Média")
    days = int(orc.days_no_reply or 0)
    if estado == "Concluído":
        return "Alta"
    if estado == "Não comprado":
        return "Baixa"
    if prioridade == "Alta" and days <= 5:
        return "Alta"
    if days >= 10:
        return "Baixa"
    return "Média"
