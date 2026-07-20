"""
================================================================================
MODULE: sync_or_pdfs
================================================================================
Responsibility:
    A retroactive/backfill script: scans the full IMAP mailbox history for
    outbound orçamento PDFs and saves any that are missing from
    dados/orc_pdfs/ for orçamentos already sitting in the DB. This is a
    one-off/occasional manual repair tool, not part of the regular sync
    pipeline.

Data flow:
    IMAP mailbox (full history, via fetch_emails_since/
    fetch_sent_from_extra_accounts) -> collect_pdfs_from_emails() groups
    first-PDF-per-OR-ref -> matched up against existing Orcamento rows
    (SQLite) -> PDF bytes written to dados/orc_pdfs/, Orcamento.pdf_filename
    updated. Run it standalone: `python3 -m scripts.sync_or_pdfs`.

Depends on:
    - app.imap_reader (fetch_emails_since, fetch_sent_from_extra_accounts)
    - app.ref_extractor (extract_all_or)
    - app.logic (is_ours)
    - app.database (SessionLocal)
    - app.models (Orcamento)

Exposes:
    safe_ref(), collect_pdfs_from_emails() (script body runs on import)

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import re
import sys
import email.message  # force-load email.message before imap_reader gets imported
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
ORC_PDFS_DIR = BASE_DIR / "dados" / "orc_pdfs"
ORC_PDFS_DIR.mkdir(parents=True, exist_ok=True)

from app.imap_reader import fetch_emails_since, fetch_sent_from_extra_accounts
from app.ref_extractor import extract_all_or
from app.logic import is_ours
from app.database import SessionLocal
from app.models import Orcamento


def safe_ref(ref: str) -> str:
    """Turn an OR reference into a filesystem-safe filename fragment (e.g. "OR_2026/12" -> "OR_2026_12")."""
    return re.sub(r"[^\w\-]", "_", ref)


def collect_pdfs_from_emails(emails: List[Dict[str, Any]]) -> Dict[str, bytes]:
    """Collect the first outbound PDF attachment seen per OR reference across a batch of emails.

    Mirrors the equivalent logic in bot.worker.run_once() (or_ref_pdfs), but
    runs over the full fetched history rather than just newly-arrived
    emails, since this script exists for retroactive backfill.

    Args:
        emails: list of raw email dicts as returned by app.imap_reader
            (expects "from", "pdf_bytes", "attachments", "subject", "body").

    Returns:
        Dict mapping OR reference -> raw PDF bytes of the first outbound
        email found carrying that reference and a PDF attachment.
    """
    result = {}
    for e in emails:
        if not is_ours(e.get("from") or ""):
            continue
        pdf_bytes_list = e.get("pdf_bytes") or []
        if not pdf_bytes_list:
            continue
        att_text = " ".join(str(a) for a in (e.get("attachments") or []))
        all_or = extract_all_or(
            e.get("subject") or "",
            e.get("body") or "",
            att_text,
        )
        for ref in all_or:
            if ref and ref not in result:
                result[ref] = pdf_bytes_list[0]
    return result


print("A ligar ao IMAP (sem limite de mensagens)...")
try:
    emails = fetch_emails_since(max_messages=5000)
    print(f"  {len(emails)} emails na conta principal")
except Exception as exc:
    print(f"  ERRO IMAP: {exc}")
    emails = []

try:
    extra = fetch_sent_from_extra_accounts(max_messages=5000)
    print(f"  {len(extra)} emails em contas extra")
    mids = {e.get("message_id") for e in emails if e.get("message_id")}
    for ex in extra:
        if ex.get("message_id") not in mids:
            emails.append(ex)
except Exception:
    pass

print(f"  Total: {len(emails)} emails\n")

print("A identificar orçamentos com PDF...")
or_pdfs = collect_pdfs_from_emails(emails)
if or_pdfs:
    print(f"  {len(or_pdfs)} orçamentos com PDF: {', '.join(sorted(or_pdfs.keys()))}")
else:
    print("  Nenhum PDF encontrado nos emails enviados.")
print()

db = SessionLocal()
saved = 0
not_in_db = []

try:
    for ref, pdf_bytes in sorted(or_pdfs.items()):
        orc = db.query(Orcamento).filter(Orcamento.referencia == ref).first()
        if not orc:
            not_in_db.append(ref)
            continue
        fname = f"orc_{safe_ref(ref)}.pdf"
        fpath = ORC_PDFS_DIR / fname
        fpath.write_bytes(pdf_bytes)
        orc.pdf_filename = fname
        saved += 1
        print(f"  [OK] {ref} → {fname} ({len(pdf_bytes)//1024}KB)")
    db.commit()
finally:
    db.close()

print()
print("=" * 50)
print(f"Concluído! {saved} PDFs guardados em dados/orc_pdfs/")
if not_in_db:
    print(f"Sem registo na DB: {', '.join(not_in_db)}")
