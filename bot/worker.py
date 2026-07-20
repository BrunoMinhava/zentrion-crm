"""
================================================================================
MODULE: worker
================================================================================
Responsibility:
    This is the email -> CRM sync engine, the heart of the whole app. It pulls
    the orçamentos Excel workbook into the SQLite DB, fetches new mail over
    IMAP, links outbound "OR" (orçamento) references and inbound "FT" (fatura)
    references into threads, works out each Orçamento's business state from
    the thread via app.logic.compute_state(), layers manual-lock overrides on
    top of that, pulls values out of PDF attachments, flags "hot" clients,
    keeps an audit trail, and writes the DB state back out to Excel.

Data flow:
    Excel (dados/orcamentos.xlsx) + IMAP mailbox -> bot.worker.run_once()
    -> EmailLog/Orcamento/FaturaPendente/OrFtLink rows (SQLite) -> re-exported
    back to Excel. Gets called either synchronously from a FastAPI route
    (app.routers.sync) or standalone via scripts/run_bot.py / run_once.py.

Depends on:
    - app.bootstrap (ensure_db_schema)
    - app.database (Base, SessionLocal, engine)
    - app.excel_sync (export_to_excel, read_excel_rows)
    - app.imap_reader (fetch_emails_since, fetch_sent_from_extra_accounts)
    - app.logic (compute_state, is_ours)
    - app.models (EmailLog, FaturaPendente, OrFtLink, Orcamento)
    - app.orcamento_enhancements (scoring/tagging/history helpers)
    - app.pdf_text (pdf_to_text)
    - app.ref_extractor (extract_ft, extract_ref_any, extract_all_or)

Exposes:
    run_once(), import_excel_only(), import_excel_to_db()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import email.utils
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

_BASE_DIR = Path(__file__).resolve().parent.parent
ORC_PDFS_DIR = _BASE_DIR / "dados" / "orc_pdfs"
ORC_PDFS_DIR.mkdir(parents=True, exist_ok=True)

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.bootstrap import ensure_db_schema
from app.database import Base, SessionLocal, engine
from app.excel_sync import export_to_excel, read_excel_rows
from app.imap_reader import fetch_emails_since, fetch_sent_from_extra_accounts
from app.logic import compute_state, is_ours
from app.models import EmailLog, FaturaPendente, OrFtLink, Orcamento
from app.orcamento_enhancements import (
    add_history_event,
    auto_score,
    log_field_changes,
    normalize_bool_int,
    normalize_motivo_perdido,
    normalize_prioridade,
    normalize_score,
    normalize_tags,
    snapshot_orcamento,
)
from app.pdf_text import pdf_to_text
from app.ref_extractor import extract_ft, extract_ref_any, extract_all_or

logger = logging.getLogger(__name__)

# These two calls happen at import time (not inside a function) because this
# module can be imported/run standalone via scripts/run_bot.py or
# scripts/run_once.py, completely separately from the FastAPI app's own
# startup sequence (app.main). Skip them and running the bot standalone
# against a fresh or outdated SQLite file would blow up on missing
# tables/columns.
Base.metadata.create_all(bind=engine)
ensure_db_schema()

VALID_ESTADOS = {"Ativo", "A confirmar", "Concluído", "Não comprado"}


def _is_terminal_estado(estado: str) -> bool:
    """True if `estado` is a terminal state where we should stop chasing follow-ups.

    A terminal estado ("Concluído" or "Não comprado") means we're done
    chasing this orçamento — no more reminder/follow-up computation needed.
    Pulled out into its own helper because the same membership check kept
    showing up almost verbatim all over this module, everywhere follow_up/
    days_no_reply get reset.

    Args:
        estado: the orçamento's current/candidate estado string.

    Returns:
        True if estado is one of the two terminal states, False otherwise.
    """
    return estado in ("Concluído", "Não comprado")


_TOTAL_KW_RE = re.compile(
    r'(?i)\b(?:total\s+(?:com\s+iva|c/?\.?\s*iva|incl\.?\s*iva|geral|final|a\s*pagar)|'
    r'valor\s+total|montante\s+total|total)',
)
_PT_NUM_RE = re.compile(r'(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})')
_US_NUM_RE = re.compile(r'(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})')


def _extract_valor_from_text(text: str) -> Optional[float]:
    """Pull the grand total out of orçamento PDF text (handles PT or US number formats).

    Scans each line for a "total"-like keyword (e.g. "total com iva", "valor
    total"), then tries to pull numbers off that line, first in Portuguese
    format (1.234,56) and, if that comes up empty, US format (1,234.56). We
    take the largest candidate found across the whole text, since PDFs often
    repeat subtotals above the actual final total line.

    Args:
        text: plain text extracted from an orçamento PDF (via pdf_to_text).

    Returns:
        The largest matching total found, or None if there's no text or no match.

    Notes:
        Per-number parse failures get logged at debug level rather than
        warning, because this loop runs over every number-looking token on
        every "total" line of every PDF we process — a tight loop where
        warning-level logging would just be noise.
    """
    if not text:
        return None
    candidates: list = []
    for line in text.splitlines():
        if not _TOTAL_KW_RE.search(line):
            continue
        nums = _PT_NUM_RE.findall(line)
        if nums:
            for n in nums:
                try:
                    v = float(n.replace('.', '').replace(',', '.'))
                    if v >= 1:
                        candidates.append(v)
                except Exception:
                    logger.debug("Failed to parse PT-format number %r on total line", n)
            continue
        nums = _US_NUM_RE.findall(line)
        for n in nums:
            try:
                v = float(n.replace(',', ''))
                if v >= 1:
                    candidates.append(v)
            except Exception:
                logger.debug("Failed to parse US-format number %r on total line", n)
    return max(candidates) if candidates else None


def extract_or(value: str) -> str:
    txt = (value or "").strip()
    if not txt:
        return ""
    txt = txt.replace("\\", "/")
    m = re.search(r"\bOR[_\s-]?(\d{4})[\s/_-]?(\d{1,6})\b", txt, flags=re.IGNORECASE)
    if not m:
        return ""
    year = m.group(1)
    num = str(int(m.group(2)))
    return f"OR_{year}/{num}"


def _safe_dt(dt_value: Any) -> Optional[datetime]:
    """Coerce a value of unknown shape (None/str/datetime) into a timezone-aware UTC datetime.

    Gets called on values coming from Excel cells, IMAP-parsed headers, and DB
    columns — all of which might hand back None, an ISO string, or an already-
    built `datetime`. Centralizing the normalization here means downstream
    code can just assume a consistent aware-UTC datetime or None, instead of
    handling three shapes everywhere.

    Args:
        dt_value: None, an ISO-8601 string (optionally "Z"-suffixed), or a
            `datetime` (naive or aware).

    Returns:
        A timezone-aware UTC `datetime`, or None if dt_value is None, not
        parseable, or not a recognized type.
    """
    if dt_value is None:
        return None
    if isinstance(dt_value, str):
        try:
            dt_value = datetime.fromisoformat(dt_value.replace("Z", "+00:00"))
        except Exception:
            logger.warning("Failed to parse datetime string %r", dt_value)
            return None
    if not isinstance(dt_value, datetime):
        return None
    if dt_value.tzinfo is None:
        return dt_value.replace(tzinfo=timezone.utc)
    return dt_value.astimezone(timezone.utc)


def _normalize_message_id(value: Optional[str]) -> str:
    """Collapse whitespace and trim stray spaces inside a Message-ID header value.

    Some mail clients wrap or pad Message-ID headers (e.g. "< id@host >"
    split across a line break). Normalizing this is what makes message-id-
    based deduplication and In-Reply-To matching actually reliable.

    Args:
        value: a raw Message-ID or In-Reply-To header value, or None.

    Returns:
        The normalized string, or "" if value is empty/None.
    """
    txt = (value or "").strip()
    if not txt:
        return ""
    txt = " ".join(txt.split())
    txt = txt.replace("< ", "<").replace(" >", ">")
    return txt


def _clean_external_email(addr: str) -> str:
    """Lowercase and validate an email address, dropping anything on our own domain.

    Args:
        addr: a raw email address string.

    Returns:
        The lowercased address if it looks valid and external, else "".
    """
    a = (addr or "").strip().lower()
    if not a or "@" not in a or is_ours(a):
        return ""
    return a


def _emails_from_header(value: str) -> List[str]:
    """Parse a To/Cc header value into a deduplicated list of external email addresses.

    Args:
        value: a raw To/Cc header string (may contain multiple addresses).

    Returns:
        Ordered list of unique, cleaned external email addresses.
    """
    items = []
    seen = set()
    for _name, addr in email.utils.getaddresses([value or ""]):
        cleaned = _clean_external_email(addr)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    return items


def _extract_best_client_name(*header_values: str) -> str:
    """Find the first plausible external display name across the given headers.

    Args:
        *header_values: raw To/Cc header strings to scan, in priority order.

    Returns:
        A display name (e.g. "João Silva"), or "" if none found.
    """
    for value in header_values:
        if not value:
            continue
        for name, addr in email.utils.getaddresses([value]):
            addr = (addr or "").strip().lower()
            name = (name or "").strip().strip('"')
            if not addr or is_ours(addr):
                continue
            if name and "@" not in name:
                return name
    return ""


def _pick_client_email(msgs: List[EmailLog], current_email: str = "") -> str:
    """Guess the client's email address from a thread's outbound messages.

    Picks whichever external address our outbound emails were sent `to` most
    often; falls back to the first outbound `cc` address, then to whatever
    email was already on record.

    Args:
        msgs: EmailLog rows for one OR thread (any order).
        current_email: the email already stored on the Orcamento, used as
            the last-resort fallback. Defaults to "".

    Returns:
        The inferred client email, or current_email (cleaned) if nothing
        better was found.
    """
    current_email = _clean_external_email(current_email)
    ordered = list(msgs or [])

    # Use the external email that shows up most often in the To field of outbound messages
    email_counts: Dict[str, int] = {}
    for m in ordered:
        if (m.direction or "").lower() != "outbound":
            continue
        for addr in _emails_from_header(m.to_addr):
            email_counts[addr] = email_counts.get(addr, 0) + 1

    if email_counts:
        return max(email_counts, key=lambda e: email_counts[e])

    # Fallback: CC field of outbound messages
    for m in ordered:
        if (m.direction or "").lower() != "outbound":
            continue
        cc_emails = _emails_from_header(m.cc_addr)
        if cc_emails:
            return cc_emails[0]

    return current_email


def _pick_client_name(msgs: List[EmailLog], chosen_email: str, current_name: str = "") -> str:
    """Guess the client's display name from a thread's outbound messages.

    Prefers a name that's already on record; otherwise looks for a To/Cc
    entry whose address matches `chosen_email` and has a display name
    attached, falling back to the best name found anywhere in the outbound
    headers.

    Args:
        msgs: EmailLog rows for one OR thread (any order).
        chosen_email: the client email already picked by _pick_client_email,
            used to match the right header entry.
        current_name: the name already stored on the Orcamento. Defaults to "".

    Returns:
        The inferred client display name, or current_name/"" if none found.
    """
    current_name = (current_name or "").strip()
    if current_name:
        return current_name

    chosen_email = _clean_external_email(chosen_email)

    for m in msgs or []:
        if (m.direction or "").lower() != "outbound":
            continue
        for value in [m.to_addr, m.cc_addr]:
            for name, addr in email.utils.getaddresses([value or ""]):
                cleaned = _clean_external_email(addr)
                name = (name or "").strip().strip('"')
                if cleaned and chosen_email and cleaned == chosen_email and name and "@" not in name:
                    return name

    best = _extract_best_client_name(
        *(m.to_addr for m in (msgs or []) if (m.direction or "").lower() == "outbound"),
        *(m.cc_addr for m in (msgs or []) if (m.direction or "").lower() == "outbound"),
    )
    return best or current_name


def _first_non_empty(*values: Any) -> str:
    """Return the first argument that stringifies to something non-empty (after stripping).

    Args:
        *values: candidate values of any type (Excel cells might come back
            as str/float/None/etc.), tried in order.

    Returns:
        The first non-empty stripped string form, or "" if all are empty.
    """
    for value in values:
        if value is None:
            continue
        txt = str(value).strip()
        if txt:
            return txt
    return ""


def _strip_accents(value: str) -> str:
    """Remove diacritics (e.g. "ã" -> "a") via NFKD normalization, for loose text matching."""
    value = unicodedata.normalize("NFKD", value or "")
    return "".join(ch for ch in value if not unicodedata.combining(ch))


def _normalize_estado_excel(value: str) -> str:
    """Map a free-form Excel "Estado" cell value to one of the four canonical VALID_ESTADOS.

    People hand-edit the Excel workbook, so this accepts common Portuguese
    synonyms/typos/accents (e.g. "activo", "fechado", "não adjudicado") and
    maps them onto the canonical estado strings used throughout the DB.

    Args:
        value: the raw "Estado" cell text.

    Returns:
        A canonical estado string, or "" if empty/unrecognized.
    """
    raw = (value or "").strip()
    if not raw:
        return ""
    key = _strip_accents(raw.lower())
    key = " ".join(key.split())
    aliases = {
        "ativo": "Ativo",
        "activa": "Ativo",
        "activo": "Ativo",
        "a confirmar": "A confirmar",
        "confirmar": "A confirmar",
        "pendente": "A confirmar",
        "concluido": "Concluído",
        "comprado": "Concluído",
        "fechado": "Concluído",
        "adjudicado": "Concluído",
        "nao comprado": "Não comprado",
        "não comprado": "Não comprado",
        "nao adjudicado": "Não comprado",
        "não adjudicado": "Não comprado",
        "perdido": "Não comprado",
        "cancelado": "Não comprado",
    }
    return aliases.get(key, raw if raw in VALID_ESTADOS else "")


def _normalize_ft_ref(value: str) -> str:
    """Normalize a free-form "FT Associada" cell value into a canonical FT reference.

    Args:
        value: raw text — expected to start with "FT" if it's a real reference.

    Returns:
        The canonical FT reference (via extract_ft), or the uppercased/
        space-stripped input as a fallback, or "" if it doesn't look like an
        FT reference at all.
    """
    txt = (value or "").strip()
    if not txt:
        return ""
    if txt.upper().startswith("FT"):
        found = extract_ft(txt)
        return found or txt.upper().replace(" ", "")
    return ""


def _is_manual_locked(orc: Orcamento, flag_name: str) -> bool:
    """True if the given manual-override flag column is set to 1 on this orçamento.

    Args:
        orc: the Orcamento row.
        flag_name: name of the boolean lock column, e.g. "estado_manual",
            "ft_associada_manual", "email_manual", "cliente_manual",
            "valor_manual".

    Returns:
        True if the flag is set, False otherwise (including if it's missing/None).
    """
    return int(getattr(orc, flag_name, 0) or 0) == 1


def _is_strong_manual_status(value: str) -> bool:
    """True if `value` normalizes to one of the two terminal manual statuses."""
    return _normalize_estado_excel(value) in {"Não comprado", "Concluído"}


def _prefer_existing_manual_status(current: str, computed: str, has_ft: bool) -> str:
    """Work out the effective estado for a non-Excel-controlled orçamento, favoring existing manual terminal states.

    Once someone's manually marked an orçamento "Concluído" or "Não
    comprado", we shouldn't silently let it get overwritten by the freshly
    computed thread state unless there's a good reason to (e.g. an FT just
    got linked). This encodes that precedence.

    Args:
        current: the orçamento's current estado value (pre-normalization).
        computed: the estado freshly computed by app.logic.compute_state().
        has_ft: whether an FT is now effectively linked to this orçamento.

    Returns:
        The estado to apply: the existing manual terminal state if it should
        win, otherwise `computed`.
    """
    current = _normalize_estado_excel(current) or (current or "").strip()
    cur = _normalize_estado_excel(current) or (current or "").strip()
    if has_ft and cur == "Concluído":
        return "Concluído"
    if cur == "Não comprado" and computed not in {"Concluído"}:
        return "Não comprado"
    if cur == "Concluído":
        return "Concluído"
    return computed


def _build_contact_indexes(_db: Session) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    """Build lookup indexes to help infer client contacts (currently a no-op stub).

    This exists as a seam for run_once()/import_excel_only() to call, so a
    future contact-resolution index (e.g. name -> email, subject -> emails
    derived from historical data) can be dropped in later without touching
    call sites.

    Args:
        _db: DB session (currently unused).

    Returns:
        A pair of empty dicts: (name_to_email, subject_to_emails).
    """
    return {}, {}


def _infer_client_email(
    db: Session,
    msgs: List[EmailLog],
    orc: Orcamento,
    name_to_email: Dict[str, str],
    subject_to_emails: Dict[str, List[str]],
) -> str:
    """Infer the client email for an orçamento from its thread messages.

    Thin wrapper around _pick_client_email, kept as its own function so the
    contact-index params (currently unused, see _build_contact_indexes) can
    get wired in later without touching callers.

    Args:
        db: DB session (currently unused).
        msgs: EmailLog rows for this orçamento's thread.
        orc: the Orcamento row, used for its current email as fallback.
        name_to_email: reserved for future contact-index lookups (unused).
        subject_to_emails: reserved for future contact-index lookups (unused).

    Returns:
        The inferred client email address.
    """
    return _pick_client_email(msgs, orc.email or "")


def import_excel_to_db(db: Session) -> Tuple[int, Set[str], Dict[str, str]]:
    """Import/merge the orçamentos Excel workbook into the Orcamento table.

    This is step 1 of run_once()'s pipeline (and the entirety of
    import_excel_only()): reads every row of dados/orcamentos.xlsx, creates
    or updates the matching Orcamento row per OR reference, and applies the
    Excel-authored estado/FT-associada as an authoritative override for the
    refs the spreadsheet controls. We treat Excel as a legitimate source of
    truth here, not just an export target, because rows get hand-edited.

    Args:
        db: active SQLAlchemy session; caller is responsible for commit().

    Returns:
        A 3-tuple:
            created: number of new Orcamento rows created from Excel rows.
            excel_controlled_refs: set of OR refs present in the workbook
                (these refs get Excel-driven state precedence downstream).
            excel_state_map: OR ref -> normalized estado, for refs where the
                workbook specified a recognizable estado.
    """
    rows = read_excel_rows()
    created = 0
    excel_controlled_refs: Set[str] = set()
    excel_state_map: Dict[str, str] = {}

    existing = {
        (ref or "").strip(): obj
        for ref, obj in db.query(Orcamento.referencia, Orcamento).all()
        if ref
    }

    seen_excel_refs = set()

    for r in rows:
        raw_ref = _first_non_empty(r.get("Referência"))
        or_ref = extract_or(raw_ref)
        if not or_ref or or_ref in seen_excel_refs:
            continue

        seen_excel_refs.add(or_ref)
        excel_controlled_refs.add(or_ref)

        orc = existing.get(or_ref)
        if not orc:
            orc = Orcamento(referencia=or_ref)
            db.add(orc)
            existing[or_ref] = orc
            created += 1

        cliente_excel = str(r.get("Cliente") or "").strip()
        email_excel = _clean_external_email(str(r.get("Email") or "").strip())
        estado_excel = _normalize_estado_excel(_first_non_empty(r.get("Estado")))
        dt_excel = _safe_dt(r.get("Data Envio"))
        ft_associada = _normalize_ft_ref(_first_non_empty(r.get("FT Associada")))
        notas_excel = str(r.get("Notas") or "").strip()
        prioridade_excel = normalize_prioridade(str(r.get("Prioridade") or "Média"))
        tags_excel = normalize_tags(str(r.get("Tags") or ""))
        lido_excel = normalize_bool_int(r.get("Lido"), default=1)
        motivo_excel = normalize_motivo_perdido(str(r.get("Motivo Perdido") or ""))
        score_excel = normalize_score(str(r.get("Score") or ""))
        hot_excel = normalize_bool_int(r.get("Cliente Quente"), default=0)
        manual_save_excel = _safe_dt(r.get("Última gravação manual"))

        orc.cliente = cliente_excel
        orc.email = email_excel
        orc.notas = notas_excel
        orc.prioridade = prioridade_excel
        orc.tags = tags_excel or None
        orc.seen = lido_excel
        orc.is_new = 0 if lido_excel == 1 else 1
        orc.motivo_perdido = motivo_excel or None
        orc.score = score_excel or orc.score or ""
        orc.hot_cliente = hot_excel
        if manual_save_excel:
            orc.last_manual_save = manual_save_excel

        if dt_excel:
            orc.data_envio = dt_excel

        if estado_excel:
            excel_state_map[or_ref] = estado_excel

        if ft_associada:
            orc.ft_associada = ft_associada
            estado_final = estado_excel or "Concluído"
            orc.estado = estado_final
            excel_state_map[or_ref] = estado_final
            if _is_terminal_estado(estado_final):
                orc.follow_up = 0
                orc.days_no_reply = 0
            else:
                orc.follow_up = 0
                orc.days_no_reply = 0

            link = db.query(OrFtLink).filter(OrFtLink.or_ref == or_ref).first()
            if link:
                link.ft_ref = ft_associada
                link.mode = "manual"
            else:
                db.add(OrFtLink(or_ref=or_ref, ft_ref=ft_associada, mode="manual"))

            pend = db.query(FaturaPendente).filter(FaturaPendente.ft_ref == ft_associada).first()
            if pend:
                db.delete(pend)
            continue

        if not ft_associada and estado_excel in {"Ativo", "A confirmar", "Não comprado"}:
            link = db.query(OrFtLink).filter(OrFtLink.or_ref == or_ref).first()
            if link:
                db.delete(link)
            orc.ft_associada = None

        if estado_excel == "Concluído":
            orc.estado = "Concluído"
            orc.follow_up = 0
            orc.days_no_reply = 0
        elif estado_excel == "Não comprado":
            orc.estado = "Não comprado"
            orc.follow_up = 0
            orc.days_no_reply = 0
            if not orc.ft_associada:
                orc.ft_associada = None
        elif estado_excel in {"Ativo", "A confirmar"}:
            orc.estado = estado_excel
            orc.follow_up = 0
            orc.days_no_reply = 0

        if not orc.score:
            orc.score = auto_score(orc)

    return created, excel_controlled_refs, excel_state_map


def _export_current_db_to_excel(db: Session) -> None:
    """Write every Orcamento row in the DB back out to dados/orcamentos.xlsx.

    Called at the end of import_excel_only() and run_once() so the Excel
    workbook (which the business also uses as a readable report) reflects
    whatever state the sync just computed.

    Args:
        db: active SQLAlchemy session.

    Returns:
        None. Writes the Excel file as a side effect (via export_to_excel).
    """
    all_rows = (
        db.query(Orcamento)
        .order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc())
        .all()
    )

    export_to_excel(
        [
            {
                "Referência": o.referencia,
                "Cliente": o.cliente or "",
                "Email": o.email or "",
                "Data Envio": o.data_envio.isoformat() if o.data_envio else "",
                "Estado": o.estado or "Ativo",
                "FT Associada": o.ft_associada or "",
                "Notas": o.notas or "",
                "Prioridade": o.prioridade or "Média",
                "Tags": o.tags or "",
                "Lido": int(o.seen or 0),
                "Motivo Perdido": o.motivo_perdido or "",
                "Score": o.score or "",
                "Cliente Quente": int(o.hot_cliente or 0),
                "Última gravação manual": o.last_manual_save.isoformat() if o.last_manual_save else "",
            }
            for o in all_rows
        ]
    )


def import_excel_only() -> Dict[str, Any]:
    """Import the Excel workbook into the DB and re-export it, without touching IMAP.

    This is the lighter-weight sibling of run_once(): runs the Excel -> DB
    import (import_excel_to_db), reapplies the Excel-controlled estado/FT
    overrides, refreshes derived fields (prioridade/tags/score/is_new), and
    writes back out to Excel. Callers reach for this (e.g. an "import Excel"
    admin action) when they want the Excel-side sync without paying the
    cost/risk of an IMAP fetch.

    Returns:
        dict with keys: "ok" (bool), "created_from_excel" (int, new rows
        created), "refs_in_db" (int, total distinct OR refs in the DB).
    """
    db: Session = SessionLocal()
    try:
        created_from_excel, excel_controlled_refs, excel_state_map = import_excel_to_db(db)
        db.commit()

        refs = {ref for (ref,) in db.query(Orcamento.referencia).all() if ref}

        for ref in sorted(refs):
            orc = db.query(Orcamento).filter(Orcamento.referencia == ref).first()
            if not orc:
                continue

            if ref in excel_controlled_refs:
                if ref in excel_state_map:
                    manual_estado = excel_state_map[ref]
                    orc.estado = manual_estado
                    if _is_terminal_estado(manual_estado):
                        orc.follow_up = 0
                        orc.days_no_reply = 0
                if orc.ft_associada and not _is_manual_locked(orc, "estado_manual"):
                    orc.estado = "Concluído"
                    orc.follow_up = 0
                    orc.days_no_reply = 0

            if not (orc.prioridade or "").strip():
                orc.prioridade = "Média"
            orc.tags = normalize_tags(orc.tags or "") or None
            orc.score = auto_score(orc)
            if int(orc.seen or 0) == 0:
                orc.is_new = 1
            elif int(orc.is_new or 0) == 1:
                orc.is_new = 0

        db.commit()
        _export_current_db_to_excel(db)

        return {
            "ok": True,
            "created_from_excel": created_from_excel,
            "refs_in_db": len(refs),
        }
    finally:
        db.close()


def _upsert_pending_ft(db: Session, ft_ref: str, log: EmailLog) -> None:
    """Record (or refresh) an FT reference seen in an email that has no OR link yet.

    Called whenever we find an FT reference in an email but can't auto-link
    it to an OR (e.g. no reply-chain parent with an or_ref). Keeps a
    FaturaPendente row up to date so it shows up in the "pending invoices"
    queue for someone to link manually.

    Args:
        db: active SQLAlchemy session.
        ft_ref: the FT reference found.
        log: the EmailLog row the reference was found in (date/from/to/
            subject get copied onto the FaturaPendente row).

    Returns:
        None. No-op if ft_ref is already linked to an OR (existing_ft found).
    """
    if db.query(OrFtLink).filter(OrFtLink.ft_ref == ft_ref).first():
        return

    existing = db.query(FaturaPendente).filter(FaturaPendente.ft_ref == ft_ref).first()
    if not existing:
        existing = FaturaPendente(ft_ref=ft_ref)
        db.add(existing)
        db.flush()

    existing.date = log.date
    existing.from_addr = log.from_addr
    existing.to_addr = log.to_addr
    existing.subject = log.subject
    existing.note = "FT pendente de associação"


def _normalize_mid(value: str) -> str:
    """Alias for _normalize_message_id, used at call sites dealing with In-Reply-To values."""
    return _normalize_message_id(value)


def _fallback_email_key(e: Dict[str, Any]) -> Tuple[str, str, str, str, str, str]:
    """Build a dedup key for a freshly IMAP-fetched email that has no Message-ID header.

    Some emails (rare, but real) show up with no Message-ID. This puts
    together a best-effort identity key from mailbox/date/from/to/subject/
    body-prefix so such emails can still get deduplicated against
    previously stored fallback-keyed EmailLog rows (see _fallback_log_key).

    Args:
        e: a raw email dict as returned by app.imap_reader (keys: "date",
            "from", "to", "subject", "body", "mailbox", ...).

    Returns:
        A 6-tuple (mailbox, date_iso, from_addr, to_addr, subject, body_prefix),
        all lowercased/stripped.
    """
    dt = _safe_dt(e.get("date"))
    dt_txt = dt.isoformat() if dt else ""
    from_addr = (e.get("from") or "").strip().lower()
    to_addr = (e.get("to") or "").strip().lower()
    subject = (e.get("subject") or "").strip().lower()
    body = (e.get("body") or "").strip()
    body_prefix = body[:250].lower()
    mailbox = (e.get("mailbox") or "").strip().lower()
    return (mailbox, dt_txt, from_addr, to_addr, subject, body_prefix)


def _fallback_log_key(log: EmailLog) -> Tuple[str, str, str, str, str, str]:
    """Build the same dedup key as _fallback_email_key, but from an already-stored EmailLog row.

    Args:
        log: an existing EmailLog DB row with no message_id.

    Returns:
        A 6-tuple in the same shape as _fallback_email_key, for comparison
        against freshly fetched emails.
    """
    dt = _safe_dt(log.date)
    dt_txt = dt.isoformat() if dt else ""
    from_addr = (log.from_addr or "").strip().lower()
    to_addr = (log.to_addr or "").strip().lower()
    subject = (log.subject or "").strip().lower()
    body = (log.body or "").strip()
    body_prefix = body[:250].lower()
    mailbox = (log.mailbox or "").strip().lower()
    return (mailbox, dt_txt, from_addr, to_addr, subject, body_prefix)


def _link_ft_to_or(db: Session, ft_ref: str, or_ref: str, mode: str = "auto") -> bool:
    """Create or confirm a link between an FT (fatura) reference and an OR (orçamento) reference.

    Respects manual locks: if the target orçamento has ft_associada_manual
    set, this only succeeds when ft_ref already matches the manually-set
    value — it never overwrites a manual choice. On a successful new link it
    also marks the orçamento "Concluído" (an invoice showing up implies the
    sale closed), unless estado_manual is locked.

    Args:
        db: active SQLAlchemy session.
        ft_ref: the FT reference to link.
        or_ref: the OR reference to link it to.
        mode: "auto" (this sync inferred the link) or "manual" (a human set
            it). Defaults to "auto".

    Returns:
        True if ft_ref is (now, or already was) linked to or_ref; False if
        ft_ref/or_ref are empty, or the link is blocked by a manual lock/
        conflicting manual link.
    """
    ft_ref = (ft_ref or "").strip()
    or_ref = (or_ref or "").strip()
    if not ft_ref or not or_ref:
        return False

    existing_ft = db.query(OrFtLink).filter(OrFtLink.ft_ref == ft_ref).first()
    if existing_ft:
        return existing_ft.or_ref == or_ref

    orc = db.query(Orcamento).filter(Orcamento.referencia == or_ref).first()
    if orc and _is_manual_locked(orc, "ft_associada_manual"):
        manual_ft = _normalize_ft_ref(orc.ft_associada or "")
        return manual_ft == ft_ref

    existing_or = db.query(OrFtLink).filter(OrFtLink.or_ref == or_ref).first()
    if existing_or:
        if (existing_or.mode or "") == "manual" and (existing_or.ft_ref or "").strip() and (existing_or.ft_ref or "").strip() != ft_ref:
            return False
        existing_or.ft_ref = ft_ref
        existing_or.mode = mode
    else:
        db.add(OrFtLink(or_ref=or_ref, ft_ref=ft_ref, mode=mode))

    pend = db.query(FaturaPendente).filter(FaturaPendente.ft_ref == ft_ref).first()
    if pend:
        db.delete(pend)

    if not orc:
        orc = Orcamento(referencia=or_ref)
        orc.is_new = 1
        orc.seen = 0
        orc.prioridade = "Média"
        db.add(orc)

    if not _is_manual_locked(orc, "ft_associada_manual"):
        orc.ft_associada = ft_ref

    if not _is_manual_locked(orc, "estado_manual"):
        orc.estado = "Concluído"
        orc.follow_up = 0
        orc.days_no_reply = 0
    return True


def _candidate_or_from_reply(db: Session, log: EmailLog) -> str:
    """Find an OR reference to associate with `log` by looking at its reply parent.

    Used when an inbound FT email itself carries no OR reference: if it's a
    reply to a message that does have one, that's a strong signal for which
    orçamento the invoice belongs to.

    Args:
        db: active SQLAlchemy session.
        log: the EmailLog row to find a candidate OR ref for.

    Returns:
        The parent message's or_ref, or "" if there's no in_reply_to, no
        matching parent row, or the parent has no or_ref.
    """
    in_reply_to = _normalize_mid(log.in_reply_to or "")
    if not in_reply_to:
        return ""
    parent = db.query(EmailLog).filter(EmailLog.message_id == in_reply_to).first()
    if parent and parent.or_ref:
        return parent.or_ref
    return ""


def _auto_associate_faturas(db: Session) -> int:
    """Try to auto-link every unlinked FT reference found in EmailLog to an OR reference.

    Walks all EmailLog rows carrying an FT reference (oldest first, so
    reply-chain parents get processed before their children), and for each
    one not already linked, tries to infer its OR via the reply chain
    (_candidate_or_from_reply) and link it (_link_ft_to_or). If that doesn't
    pan out, it falls back to recording it as a pending/unlinked FT
    (_upsert_pending_ft).

    Args:
        db: active SQLAlchemy session.

    Returns:
        Number of new auto-links successfully created.
    """
    auto_links = 0
    ft_logs = (
        db.query(EmailLog)
        .filter(EmailLog.ft_ref.isnot(None))
        .order_by(EmailLog.date.asc(), EmailLog.id.asc())
        .all()
    )

    for log in ft_logs:
        ft_ref = (log.ft_ref or "").strip()
        if not ft_ref:
            continue

        if db.query(OrFtLink).filter(OrFtLink.ft_ref == ft_ref).first():
            continue

        or_ref = _candidate_or_from_reply(db, log)

        if or_ref and _link_ft_to_or(db, ft_ref, or_ref, mode="auto"):
            auto_links += 1
        else:
            _upsert_pending_ft(db, ft_ref, log)

    return auto_links


def _backfill_email_or_refs(db: Session) -> int:
    """Re-scan existing email_logs rows that have no or_ref and fill them in.

    We need this because the regex in ref_extractor.py got updated to also
    match "Orçamento 2026/NNN" (it used to only catch "OR_2026/NNN"). Rows
    already sitting in the DB never get reprocessed on their own, since
    message-id deduplication skips them — so this backfill re-runs the
    current extraction logic over the old rows, once per sync run. Called
    near the start of run_once(), before new emails are fetched.

    Args:
        db: active SQLAlchemy session; commits internally when rows change.

    Returns:
        Total number of rows touched: existing rows that got an or_ref
        filled in, plus new synthetic EmailLog rows created for outbound
        emails that reference multiple OR numbers (second pass below).
    """
    from app.ref_extractor import extract_all_or as _extract_all_or

    # Only look at rows with no ref, oldest-first so reply-chain parents
    # are already updated before we get to their children.
    rows = (
        db.query(EmailLog)
        .filter(
            (EmailLog.or_ref.is_(None)) | (EmailLog.or_ref == "")
        )
        .order_by(EmailLog.date.asc(), EmailLog.id.asc())
        .all()
    )

    updated = 0
    for log in rows:
        subject = log.subject or ""
        body = log.body or ""
        try:
            att_names = " ".join(json.loads(log.attachments or "[]"))
        except Exception:
            logger.warning(
                "Failed to parse attachments JSON for EmailLog id=%s during backfill; "
                "falling back to raw attachments value",
                log.id,
            )
            att_names = log.attachments or ""

        all_or = _extract_all_or(subject, body, att_names)
        or_ref = all_or[0] if all_or else None

        # Inbound mail with no direct ref: try inheriting one from its parent
        if not or_ref and (log.direction or "") == "inbound":
            in_reply_to = _normalize_mid(log.in_reply_to or "")
            if in_reply_to:
                parent = db.query(EmailLog).filter(EmailLog.message_id == in_reply_to).first()
                if parent and parent.or_ref:
                    or_ref = parent.or_ref

        if or_ref:
            log.or_ref = or_ref
            if not (log.reference or "").strip():
                log.reference = or_ref
            if (log.doc_type or "") == "other":
                log.doc_type = "OR"
            updated += 1

    if updated:
        db.commit()

    # Second pass: emails that already have an or_ref but whose attachments
    # point at additional OR numbers too (e.g. one email with 8 PDFs sent in
    # bulk). The main log row keeps its original or_ref; we synthesize extra
    # rows for the other refs, same as the live sync does for new emails.
    outbound_logs = (
        db.query(EmailLog)
        .filter(
            EmailLog.or_ref.isnot(None),
            EmailLog.or_ref != "",
            EmailLog.direction == "outbound",
            EmailLog.attachments.isnot(None),
        )
        .order_by(EmailLog.date.asc(), EmailLog.id.asc())
        .all()
    )

    extra_created = 0
    for log in outbound_logs:
        try:
            att_names = " ".join(json.loads(log.attachments or "[]"))
        except Exception:
            logger.warning(
                "Failed to parse attachments JSON for EmailLog id=%s during multi-OR backfill; "
                "falling back to raw attachments value",
                log.id,
            )
            att_names = log.attachments or ""

        all_or = _extract_all_or(log.subject or "", log.body or "", att_names)
        if len(all_or) <= 1:
            continue

        for extra_ref in all_or:
            if extra_ref == log.or_ref:
                continue
            # Skip if a log for this ref is already there on the same date/subject
            already = db.query(EmailLog).filter(
                EmailLog.or_ref == extra_ref,
                EmailLog.date == log.date,
                EmailLog.direction == "outbound",
            ).first()
            if already:
                continue

            extra_log = EmailLog(
                mailbox=log.mailbox,
                message_id=None,
                in_reply_to=log.in_reply_to,
                date=log.date,
                from_addr=log.from_addr,
                to_addr=log.to_addr,
                cc_addr=log.cc_addr,
                subject=log.subject,
                body=log.body,
                attachments=log.attachments,
                reference=extra_ref,
                or_ref=extra_ref,
                ft_ref=None,
                doc_type="OR",
                direction="outbound",
            )
            db.add(extra_log)
            extra_created += 1

    if extra_created:
        db.commit()

    return updated + extra_created


def run_once() -> Dict[str, Any]:
    """Run one full pass of the email -> CRM sync pipeline. This is the core of the whole module.

    If you're trying to understand how this app works, start here. This is
    the main entry point — gets called by the FastAPI sync route
    (app.routers.sync), by scripts/run_bot.py's polling loop, and by
    scripts/run_once.py's one-shot CLI. Roughly speaking, here's the journey
    a sync run takes, in order:

        1. Excel import: import_excel_to_db() merges dados/orcamentos.xlsx
           into the Orcamento table, figuring out which OR refs the
           workbook "controls" and what estado it's claiming for each.
        2. Backfill: _backfill_email_or_refs() re-scans old EmailLog rows
           for OR refs the current (maybe newer) regex would now catch, and
           synthesizes extra rows for multi-OR outbound emails.
        3. IMAP fetch: fetch_emails_since() (+ fetch_sent_from_extra_accounts())
           pull down new mail. If this fails, we swallow it into
           `imap_error` and keep going — the rest of the sync still runs
           against whatever's already in the DB.
        4. Dedup/insert EmailLog: each fetched email gets deduped by
           normalized Message-ID (or a fallback content-hash key for mails
           that don't have one), classified inbound/outbound, tagged with
           its OR/FT reference, and inserted as an EmailLog row.
        5. FT/OR auto-linking: _auto_associate_faturas() links FT (invoice)
           references to OR (quote) references by inferring from the reply
           chain.
        6. Per-OR state computation: for every OR ref touched, we rebuild
           the full thread and hand it to app.logic.compute_state() to work
           out estado/follow_up/days_no_reply/last_activity/last_from.
        7. Manual-lock override layering: on top of that computed state, we
           layer per-field manual locks (estado_manual, ft_associada_manual,
           email_manual, cliente_manual, valor_manual) plus Excel-controlled
           precedence (_prefer_existing_manual_status, excel_state_map), so
           a human's edits never get silently clobbered.
        8. PDF/value extraction: the first outbound PDF per OR ref gets
           saved to disk (ORC_PDFS_DIR) and its grand total gets parsed out
           via _extract_valor_from_text(), unless valor_manual is locked.
        9. hot_cliente flagging: orçamentos get flagged "hot" if the client
           email shows up 3+ times or priority is "Alta".
        10. Audit trail + Excel re-export: snapshot_orcamento()/
            log_field_changes()/add_history_event() record whatever
            changed, then _export_current_db_to_excel() writes the final
            state back out to the workbook.

    Returns:
        A dict summarizing the run, with keys: "ok", "imap_error",
        "excel_error", "warnings" (list combining the two errors),
        "emails_found", "email_logs_inserted", "email_logs_skipped",
        "or_refs" (count), "created_from_excel", "ft_pendentes" (count of
        still-unlinked FaturaPendente rows), "auto_ft_links".

    Notes:
        Unlike `/api/nefs/sync` (see app.routers.sync), this function has no
        re-entrancy lock — nothing stops two overlapping calls (say, the
        polling loop in scripts/run_bot.py firing while a manual sync is
        also mid-flight) from racing on the same SQLite DB. That's a known
        gap, already flagged as a roadmap item elsewhere in the project, and
        we're leaving it as-is here — adding a lock would be a behavior
        change, which is out of scope for this pass.
    """
    db: Session = SessionLocal()
    try:
        created_from_excel, excel_controlled_refs, excel_state_map = import_excel_to_db(db)
        db.commit()

        # Backfill or_ref on old email_logs rows saved before the regex
        # got extended to match "Orçamento 2026/NNN".
        _backfill_email_or_refs(db)

        inserted_logs = 0
        skipped_dupe = 0
        imap_error = ""

        existing_message_ids = {
            _normalize_message_id(mid)
            for (mid,) in db.query(EmailLog.message_id).all()
            if _normalize_message_id(mid)
        }

        fallback_seen = set()
        for row in db.query(EmailLog).all():
            if not _normalize_message_id(row.message_id):
                fallback_seen.add(_fallback_log_key(row))

        try:
            emails = fetch_emails_since()
            try:
                extra = fetch_sent_from_extra_accounts()
                # merge in, deduplicating by message-id
                existing_mids = {e.get("message_id") for e in emails if e.get("message_id")}
                for ex in extra:
                    if ex.get("message_id") not in existing_mids:
                        emails.append(ex)
                        if ex.get("message_id"):
                            existing_mids.add(ex.get("message_id"))
            except Exception:
                logger.warning("Failed to fetch/merge sent mail from extra IMAP accounts", exc_info=True)
        except Exception as exc:
            logger.exception("IMAP fetch_emails_since() failed; continuing sync with zero fetched emails")
            emails = []
            imap_error = str(exc)

        # Grab the first outbound PDF per OR ref, for auto-save later
        or_ref_pdfs: Dict[str, bytes] = {}
        for e in emails:
            _from = e.get("from") or ""
            if not is_ours(_from):
                continue
            _pdf_bytes_list = e.get("pdf_bytes") or []
            if not _pdf_bytes_list:
                continue
            _all_or = extract_all_or(
                e.get("subject") or "",
                e.get("body") or "",
                " ".join(a.get("filename", "") if isinstance(a, dict) else str(a) for a in (e.get("attachments") or [])),
            )
            for _ref in _all_or:
                if _ref and _ref not in or_ref_pdfs:
                    or_ref_pdfs[_ref] = _pdf_bytes_list[0]

        for e in emails:
            mid_raw = _normalize_message_id(e.get("message_id"))
            mid = mid_raw or None

            if mid and mid in existing_message_ids:
                existing_log = db.query(EmailLog).filter(EmailLog.message_id == mid).first()
                if existing_log:
                    changed = False
                    fresh_to = e.get("to") or ""
                    fresh_cc = e.get("cc") or ""
                    fresh_from = e.get("from") or ""
                    if fresh_to and not (existing_log.to_addr or "").strip():
                        existing_log.to_addr = fresh_to
                        changed = True
                    if fresh_cc and not (existing_log.cc_addr or "").strip():
                        existing_log.cc_addr = fresh_cc
                        changed = True
                    if fresh_from and not (existing_log.from_addr or "").strip():
                        existing_log.from_addr = fresh_from
                        changed = True
                    if changed:
                        db.flush()
                skipped_dupe += 1
                continue

            if not mid:
                fb_key = _fallback_email_key(e)
                if fb_key in fallback_seen:
                    skipped_dupe += 1
                    continue

            subject = e.get("subject") or ""
            body = e.get("body") or ""
            attachments = e.get("attachments") or []
            pdf_bytes_list = e.get("pdf_bytes") or []
            pdf_texts = [pdf_to_text(b) for b in pdf_bytes_list if b]
            attachment_names = " ".join(attachments)

            all_texts = [attachment_names, subject, body, " ".join(pdf_texts)]
            all_or_refs = extract_all_or(*all_texts)
            raw_or_ref = all_or_refs[0] if all_or_refs else None
            ft_ref = (
                extract_ref_any(attachment_names, kind="FT")
                or extract_ref_any(subject, kind="FT")
                or extract_ref_any(body, kind="FT")
                or extract_ref_any(" ".join(pdf_texts), kind="FT")
            )

            from_addr = e.get("from") or ""
            direction = "outbound" if is_ours(from_addr) else "inbound"

            or_ref = ""
            if direction == "outbound":
                or_ref = raw_or_ref or ""
            else:
                in_reply_to = _normalize_mid(e.get("in_reply_to"))
                if in_reply_to:
                    parent = db.query(EmailLog).filter(EmailLog.message_id == in_reply_to).first()
                    if parent and parent.or_ref:
                        or_ref = parent.or_ref

            main_ref = or_ref or ft_ref

            log = EmailLog(
                mailbox=e.get("mailbox") or "INBOX",
                message_id=mid,
                in_reply_to=e.get("in_reply_to"),
                date=_safe_dt(e.get("date")),
                from_addr=from_addr,
                to_addr=e.get("to") or "",
                cc_addr=e.get("cc") or "",
                subject=subject,
                body=body,
                attachments=json.dumps(attachments, ensure_ascii=False),
                reference=main_ref,
                or_ref=or_ref,
                ft_ref=ft_ref,
                doc_type="OR" if or_ref else ("FT" if ft_ref else "other"),
                direction=direction,
            )
            db.add(log)

            if mid:
                existing_message_ids.add(mid)
            else:
                fallback_seen.add(_fallback_email_key(e))

            inserted_logs += 1

            if ft_ref:
                _upsert_pending_ft(db, ft_ref, log)

            # Outbound email referencing multiple ORs at once: log each extra ref too
            if direction == "outbound" and len(all_or_refs) > 1:
                for extra_ref in all_or_refs[1:]:
                    extra_log = EmailLog(
                        mailbox=e.get("mailbox") or "INBOX",
                        message_id=None,
                        in_reply_to=e.get("in_reply_to"),
                        date=_safe_dt(e.get("date")),
                        from_addr=from_addr,
                        to_addr=e.get("to") or "",
                        cc_addr=e.get("cc") or "",
                        subject=subject,
                        body=body,
                        attachments=json.dumps(attachments, ensure_ascii=False),
                        reference=extra_ref,
                        or_ref=extra_ref,
                        ft_ref=None,
                        doc_type="OR",
                        direction=direction,
                    )
                    fb_key_extra = extra_ref + "|" + (subject or "") + "|" + str(_safe_dt(e.get("date")))
                    if fb_key_extra not in fallback_seen:
                        db.add(extra_log)
                        fallback_seen.add(fb_key_extra)
                        inserted_logs += 1

        db.commit()

        auto_ft_links = _auto_associate_faturas(db)
        db.commit()

        refs = {ref for (ref,) in db.query(Orcamento.referencia).all() if ref}

        outbound_or_refs = (
            db.query(EmailLog.or_ref)
            .filter(EmailLog.or_ref.isnot(None))
            .filter(EmailLog.direction == "outbound")
            .distinct()
            .all()
        )
        refs |= {ref for (ref,) in outbound_or_refs if ref}

        name_to_email, subject_to_emails = _build_contact_indexes(db)

        for ref in sorted(refs):
            msgs = (
                db.query(EmailLog)
                .filter(EmailLog.or_ref == ref)
                .order_by(EmailLog.date.asc(), EmailLog.id.asc())
                .all()
            )

            has_outbound_or = any((m.direction or "").lower() == "outbound" for m in msgs)
            if not has_outbound_or and ref not in excel_controlled_refs:
                continue

            orc = db.query(Orcamento).filter(Orcamento.referencia == ref).first()
            created_now = False
            if not orc:
                orc = Orcamento(referencia=ref)
                orc.is_new = 1
                orc.seen = 0
                orc.prioridade = "Média"
                db.add(orc)
                created_now = True
            # Auto-save the PDF from the email if we haven't already got one
            if not (orc.pdf_filename or "").strip() and ref in or_ref_pdfs:
                try:
                    safe_ref = re.sub(r"[^\w\-]", "_", ref)
                    pdf_fname = f"orc_{safe_ref}.pdf"
                    pdf_path = ORC_PDFS_DIR / pdf_fname
                    with open(pdf_path, "wb") as _f:
                        _f.write(or_ref_pdfs[ref])
                    orc.pdf_filename = pdf_fname
                except Exception:
                    logger.warning("Failed to auto-save PDF attachment for OR ref %s", ref, exc_info=True)

            # Auto-extract the valor from the PDF (skip if it was set manually)
            if not _is_manual_locked(orc, "valor_manual") and not orc.valor:
                try:
                    pdf_bytes = or_ref_pdfs.get(ref)
                    if not pdf_bytes and (orc.pdf_filename or "").strip():
                        _p = ORC_PDFS_DIR / orc.pdf_filename
                        if _p.exists():
                            pdf_bytes = _p.read_bytes()
                    if pdf_bytes:
                        extracted = _extract_valor_from_text(pdf_to_text(pdf_bytes))
                        if extracted:
                            orc.valor = extracted
                except Exception:
                    logger.warning("Failed to auto-extract valor from PDF for OR ref %s", ref, exc_info=True)

            before_snapshot = snapshot_orcamento(orc)

            thread = [
                {
                    "date": m.date,
                    "from": m.from_addr,
                    "subject": m.subject or "",
                    "body": m.body or "",
                    "direction": m.direction or "unknown",
                }
                for m in msgs
            ]

            estado, follow_up, days_no_reply, last_dt, last_from = compute_state(thread)

            first_outbound_date = next(
                (m.date for m in msgs if (m.direction or "").lower() == "outbound" and m.date),
                None,
            )
            first_any_date = next((m.date for m in msgs if m.date), None)

            if first_outbound_date:
                orc.data_envio = first_outbound_date
            elif first_any_date and not orc.data_envio:
                orc.data_envio = first_any_date

            manual_link = db.query(OrFtLink).filter(OrFtLink.or_ref == ref).first()
            effective_ft = (manual_link.ft_ref if manual_link else None) or _normalize_ft_ref(orc.ft_associada or "")
            if not _is_manual_locked(orc, "ft_associada_manual"):
                orc.ft_associada = effective_ft or None

            if ref in excel_controlled_refs:
                if _is_manual_locked(orc, "estado_manual"):
                    manual_estado = _normalize_estado_excel(orc.estado or "") or (orc.estado or "Ativo")
                    orc.estado = manual_estado
                    if _is_terminal_estado(manual_estado):
                        orc.follow_up = 0
                        orc.days_no_reply = 0
                    else:
                        orc.follow_up = 1 if follow_up else 0
                        orc.days_no_reply = days_no_reply
                elif effective_ft:
                    orc.estado = "Concluído"
                    orc.follow_up = 0
                    orc.days_no_reply = 0
                elif ref in excel_state_map:
                    manual_estado = excel_state_map[ref]
                    orc.estado = manual_estado
                    if _is_terminal_estado(manual_estado):
                        orc.follow_up = 0
                        orc.days_no_reply = 0
                    else:
                        orc.follow_up = 1 if follow_up else 0
                        orc.days_no_reply = days_no_reply

                orc.last_activity = last_dt
                orc.last_from = last_from
            else:
                if not _is_manual_locked(orc, "email_manual"):
                    chosen_email = _infer_client_email(db, msgs, orc, name_to_email, subject_to_emails)
                    if chosen_email:
                        current_email = _clean_external_email(orc.email or "")
                        if not current_email:
                            orc.email = chosen_email
                        elif current_email != chosen_email:
                            # Only swap it out if the current email never shows up in an outbound send
                            outbound_emails: set = set()
                            for _m in msgs:
                                if (_m.direction or "").lower() == "outbound":
                                    for _a in _emails_from_header(_m.to_addr):
                                        outbound_emails.add(_a)
                            if current_email not in outbound_emails:
                                orc.email = chosen_email

                if not _is_manual_locked(orc, "cliente_manual") and not (orc.cliente or "").strip():
                    best_name = _pick_client_name(msgs, (orc.email or ""), orc.cliente or "")
                    if best_name:
                        orc.cliente = best_name

                if _is_manual_locked(orc, "estado_manual"):
                    manual_estado = _normalize_estado_excel(orc.estado or "") or (orc.estado or "Ativo")
                    orc.estado = manual_estado
                    orc.follow_up = 0 if _is_terminal_estado(manual_estado) else (1 if follow_up else 0)
                    orc.days_no_reply = 0 if _is_terminal_estado(manual_estado) else days_no_reply
                elif effective_ft:
                    orc.estado = "Concluído"
                    orc.follow_up = 0
                    orc.days_no_reply = 0
                elif msgs:
                    final_estado = _prefer_existing_manual_status(orc.estado or "", estado, bool(effective_ft))
                    orc.estado = final_estado
                    orc.follow_up = 0 if _is_terminal_estado(final_estado) else (1 if follow_up else 0)
                    orc.days_no_reply = 0 if _is_terminal_estado(final_estado) else days_no_reply
                elif _is_strong_manual_status(orc.estado or ""):
                    orc.estado = _normalize_estado_excel(orc.estado or "") or orc.estado
                    orc.follow_up = 0
                    orc.days_no_reply = 0

                orc.last_activity = last_dt
                orc.last_from = last_from

            if not (orc.prioridade or "").strip():
                orc.prioridade = "Média"
            orc.tags = normalize_tags(orc.tags or "") or None
            if int(orc.seen or 0) == 0:
                orc.is_new = 1
            elif int(orc.is_new or 0) == 1:
                orc.is_new = 0
            orc.score = auto_score(orc)

            after_snapshot = snapshot_orcamento(orc)
            if created_now:
                add_history_event(
                    db,
                    ref,
                    event_type="orcamento_criado",
                    title="Orçamento criado automaticamente",
                    details="Registo criado pelo sync de emails.",
                    source="sync",
                )
            log_field_changes(db, ref, before_snapshot, after_snapshot, source="sync")

        email_count_map = {
            (email or "").strip().lower(): int(total or 0)
            for email, total in (
                db.query(Orcamento.email, func.count(Orcamento.id))
                .filter(Orcamento.email.isnot(None))
                .group_by(Orcamento.email)
                .all()
            )
            if (email or "").strip()
        }
        for orc in db.query(Orcamento).all():
            before_hot = snapshot_orcamento(orc)
            email_key = (orc.email or "").strip().lower()
            has_volume = email_key and email_count_map.get(email_key, 0) >= 3
            is_priority = normalize_prioridade(orc.prioridade or "Média") == "Alta"
            orc.hot_cliente = 1 if (has_volume or is_priority) else 0
            if not (orc.score or "").strip():
                orc.score = auto_score(orc)
            after_hot = snapshot_orcamento(orc)
            log_field_changes(db, orc.referencia, before_hot, after_hot, source="sync")

        db.commit()

        excel_error = ""
        try:
            _export_current_db_to_excel(db)
        except Exception as exc:
            logger.exception("Failed to re-export DB state to dados/orcamentos.xlsx")
            excel_error = str(exc)

        pending = db.query(FaturaPendente).count()
        warnings = []
        if imap_error:
            warnings.append(f"IMAP: {imap_error}")
        if excel_error:
            warnings.append(f"Excel: {excel_error}")

        return {
            "ok": True,
            "imap_error": imap_error,
            "excel_error": excel_error,
            "warnings": warnings,
            "emails_found": len(emails),
            "email_logs_inserted": inserted_logs,
            "email_logs_skipped": skipped_dupe,
            "or_refs": len(refs),
            "created_from_excel": created_from_excel,
            "ft_pendentes": pending,
            "auto_ft_links": auto_ft_links,
        }
    finally:
        db.close()
