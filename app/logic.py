"""
================================================================================
MODULE: logic
================================================================================
Responsibility:
    A keyword-based state machine that figures out an Orçamento's business
    `estado` (Ativo / A confirmar / Não comprado) and follow-up flag by
    reading through the chronological email thread attached to it. This is
    the core "is this quote still alive" heuristic that both the sync jobs
    and the UI lean on.

Data flow:
    email_logs rows (grouped by OR/FT reference) -> app.logic.compute_state()
    -> {estado, follow_up, days_no_reply, last_activity, last_from} written
    back onto the Orcamento row by app.services / app.routers.

Depends on:
    - app.config (OUR_EMAILS)

Exposes:
    is_ours(), compute_state()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import datetime
import logging
from typing import Dict, List, Optional, Tuple

from app.config import OUR_EMAILS

logger = logging.getLogger(__name__)

POSITIVE = [
    "aceito", "aceitamos", "aceite", "adjudicado", "confirmo", "confirmamos",
    "avançar", "avancar", "pode avançar", "pode avancar", "encomendar", "encomenda",
    "aprovado", "ok"
]

NEGATIVE = [
    "não avançamos", "nao avancamos", "não vamos avançar", "nao vamos avancar",
    "não iremos avançar", "nao iremos avancar", "não vamos adjudicar", "nao vamos adjudicar",
    "cancelar", "cancelado", "cancelada", "sem interesse", "sem efeito",
    "não pretendo", "nao pretendo", "não queremos", "nao queremos",
    "não quero", "nao quero", "não aceito", "nao aceito", "recusar", "recusado",
    "não adjudicado", "nao adjudicado", "não foi aprovado", "nao foi aprovado",
    "não aprovado", "nao aprovado", "não selecionado", "nao selecionado",
    "de momento não", "de momento nao", "para já não", "para ja nao",
    "not moving forward", "not interested", "declined", "decline"
]

FOLLOWUP_DAYS = 7


def _to_aware_utc(dt: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    """Make a datetime timezone-aware UTC, assuming naive datetimes are already UTC.

    Args:
        dt: a datetime (naive or aware), or None.

    Returns:
        Timezone-aware UTC datetime, or None if `dt` was None/not a datetime.
    """
    if dt is None or not isinstance(dt, datetime.datetime):
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def _parse_any_date(value: object) -> Optional[datetime.datetime]:
    """Best-effort parse a date coming from wherever (DB rows, IMAP, JSON) into aware UTC.

    Args:
        value: a `datetime.datetime`, an ISO-8601 string, or anything else.

    Returns:
        Timezone-aware UTC datetime, or None if `value` is None or we
        couldn't parse it. Never raises — callers just treat an unparseable
        date as "unknown".
    """
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return _to_aware_utc(value)
    if isinstance(value, str):
        try:
            return _to_aware_utc(datetime.datetime.fromisoformat(value.replace("Z", "+00:00")))
        except Exception:
            logger.warning("Could not parse date string %r as ISO-8601; treating as unknown.", value)
            return None
    return None


def is_ours(addr: str) -> bool:
    """Check whether an email address is one of our own configured mailboxes.

    Used to tell inbound (customer) apart from outbound (us) messages in a
    thread. This matches by substring against `app.config.OUR_EMAILS`
    (case-insensitive) rather than exact equality, since From/To headers
    usually carry a display name alongside the address.

    Args:
        addr: raw email address or "Name <addr>" header value.

    Returns:
        True if any configured own-email fragment shows up in `addr`.
    """
    a = (addr or "").lower().strip()
    for o in (OUR_EMAILS or []):
        if o and o.lower() in a:
            return True
    return False


def _contains_any(text: str, words: List[str]) -> bool:
    """Case-insensitive: does `text` contain any of `words`?"""
    t = (text or "").lower()
    return any(w in t for w in words)


def compute_state(thread: List[Dict]) -> Tuple[str, bool, int, datetime.datetime, str]:
    """Figure out an Orçamento's business state from its email thread, in date order.

    This is the heart of the whole CRM: hand it every email (inbound and
    outbound) tied to one OR/FT reference, and it decides whether the quote
    is still "Ativo" (nothing conclusive yet), needs "A confirmar" (customer
    spoke last, or we're overdue chasing them), or "Não comprado" (the
    customer said something like "não vamos avançar" at some point).

    How the heuristic actually works, in plain terms:
    - If a NEGATIVE keyword shows up anywhere in the customer's messages,
      that wins, full stop. Once someone's told us "não vamos avançar",
      them going quiet afterwards shouldn't quietly flip the deal back to
      "Ativo" — a clear "no" doesn't get walked back by silence.
    - If nobody said no, but the customer's message is the last one in the
      thread, we owe them a reply — that's "A confirmar".
    - If it's been FOLLOWUP_DAYS or more since anyone said anything and the
      deal isn't already closed out, we flag `follow_up`. And if *we* were
      the last ones to talk, the state also becomes "A confirmar" — because
      really we're the ones waiting/nudging at that point.
    - POSITIVE keywords are collected but deliberately NOT used to drive any
      state change here. They're exposed for callers/UI that want to show a
      "looks accepted" hint, but we didn't want this function auto-closing a
      deal off a loose keyword match — a false "yes" here is a lot more
      costly than missing a genuine one.

    Args:
        thread: list of email dicts (each with at least `date`, `from`,
            `direction` ("inbound"/"outbound"), `subject`, `body`). Mutated
            in place: each message's `date` gets normalized to aware UTC.

    Returns:
        Tuple of (estado, follow_up, days_since_last, last_activity_dt,
        last_from):
        - estado: "Ativo" | "A confirmar" | "Não comprado"
        - follow_up: True if we're overdue for a follow-up and the deal
          isn't already closed
        - days_since_last: whole days since the most recent message
        - last_activity_dt: aware UTC datetime of the most recent message
          (or `now` if the thread is empty)
        - last_from: the From header of the most recent message ("" if empty)
    """
    for m in thread:
        m["date"] = _parse_any_date(m.get("date"))

    def _sort_key(m):
        return m["date"] or datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)

    msgs = sorted(thread, key=_sort_key)
    now = datetime.datetime.now(datetime.timezone.utc)

    if not msgs:
        return "Ativo", False, 0, now, ""

    last = msgs[-1]
    last_dt = _to_aware_utc(last.get("date")) or now
    last_from = (last.get("from") or "")
    days_since_last = max(0, (now - last_dt).days)

    inbound_text = "\n".join(
        f"{m.get('subject') or ''}\n{m.get('body') or ''}"
        for m in msgs
        if (m.get("direction") or "").lower() == "inbound"
    )

    estado = "Ativo"
    if _contains_any(inbound_text, NEGATIVE):
        estado = "Não comprado"
    elif (last.get("direction") or "").lower() == "inbound":
        estado = "A confirmar"

    follow_up = False
    if estado not in ["Concluído", "Não comprado"]:
        if days_since_last >= FOLLOWUP_DAYS:
            follow_up = True
            if (last.get("direction") or "").lower() == "outbound":
                estado = "A confirmar"

    return estado, follow_up, days_since_last, last_dt, last_from
