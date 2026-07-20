"""
================================================================================
MODULE: imap_reader
================================================================================
Responsibility:
    The low-level IMAP client that fetches raw email messages (inbox + sent
    folders, across the primary account and any extra accounts configured)
    and decodes them into plain dicts with body text, headers, and PDF
    attachment bytes pulled out.

Data flow:
    IMAP mailbox (via imaplib) -> app.imap_reader.fetch_emails_since() /
    fetch_sent_from_extra_accounts() -> list of message dicts -> consumed by
    app.services (email sync into EmailLog rows) and app.nef_sync (scanning
    sent-folder PDF attachments for NEF documents).

Depends on:
    - app.config (IMAP_HOST, IMAP_PORT, EMAIL_USER, EMAIL_PASS, START_DATE,
      EXTRA_IMAP_USERS, EXTRA_IMAP_PASSES)

Exposes:
    MAILBOXES, SENT_MAILBOXES, fetch_emails_since(),
    fetch_sent_from_extra_accounts()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import datetime
import email
import email.utils
import imaplib
import logging
import re
import socket
from email.header import decode_header
from typing import Any, Dict, List, Optional, Tuple

from app.config import IMAP_HOST, IMAP_PORT, EMAIL_USER, EMAIL_PASS, START_DATE, EXTRA_IMAP_USERS, EXTRA_IMAP_PASSES

logger = logging.getLogger(__name__)

MAILBOXES = ["INBOX", "Sent", "Sent Messages", "Sent Items", "Enviados", "INBOX.Sent", "INBOX.Sent Items"]
SENT_MAILBOXES = ["Sent", "Sent Messages", "Sent Items", "Enviados", "INBOX.Sent", "INBOX.Sent Items"]
SENT_HINTS = ["sent", "enviad", "itens enviados", "sent items", "sent messages"]

def _decode(s: Optional[str]) -> str:
    """Decode a raw (possibly MIME-encoded-word) email header value into plain text.

    Args:
        s: raw header string (e.g. from `msg.get("Subject")`), or None.

    Returns:
        Decoded text, all the encoded-word parts joined together. Empty
        string if `s` is falsy.
    """
    if not s:
        return ""
    parts = decode_header(s)
    out = ""
    for t, enc in parts:
        if isinstance(t, bytes):
            out += t.decode(enc or "utf-8", errors="ignore")
        else:
            out += t
    return out

def _strip_html(html: str) -> str:
    """Convert an HTML email body to plain text via light regex stripping — not a real HTML parser.

    Args:
        html: raw HTML body string.

    Returns:
        Plain text with script/style blocks removed, <br>/</p> turned into
        newlines, remaining tags stripped, &nbsp; turned into spaces, and
        whitespace collapsed.
    """
    html = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html or "")
    html = re.sub(r"(?i)<br\s*/?>", "\n", html or "")
    html = re.sub(r"(?i)</p>", "\n", html or "")
    html = re.sub(r"(?s)<[^>]+>", " ", html or "")
    html = re.sub(r"&nbsp;", " ", html)
    return re.sub(r"\s+", " ", html).strip()

def _get_body(msg: email.message.Message) -> str:
    """Pull the best available plain-text body out of an email message.

    Prefers any `text/plain` MIME part(s); if there aren't any, falls back
    to converting `text/html` part(s) to plain text via `_strip_html`.
    Attachment parts (Content-Disposition: attachment) get skipped so
    attached documents don't leak into the body text.

    Args:
        msg: a parsed `email.message.Message` (multipart or not).

    Returns:
        Joined plain-text body, or the stripped-HTML fallback if there was
        no text/plain part. May be "" if the message has no readable body
        parts at all.
    """
    plain_parts = []
    html_parts = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disp:
                continue
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="ignore")
            if ctype == "text/plain":
                plain_parts.append(decoded)
            elif ctype == "text/html":
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True) or b""
        charset = msg.get_content_charset() or "utf-8"
        decoded = payload.decode(charset, errors="ignore")
        if msg.get_content_type() == "text/html":
            html_parts.append(decoded)
        else:
            plain_parts.append(decoded)
    body = "\n".join([p for p in plain_parts if p]).strip()
    if body:
        return body
    html_body = "\n".join([p for p in html_parts if p]).strip()
    return _strip_html(html_body)

def _get_attachments(msg: email.message.Message) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Walk an email's MIME parts (including nested rfc822 forwards) collecting attachment names and PDF bytes.

    Recurses into `message/rfc822` parts (a forwarded email embedded as an
    attachment) so PDFs buried inside a forwarded message still get found.
    We detect PDFs by Content-Type OR filename extension, since some mail
    clients mislabel the Content-Type on PDF attachments.

    Args:
        msg: a parsed `email.message.Message`.

    Returns:
        Tuple of:
        - list of every attachment filename found (any type, decoded)
        - list of PDF attachment dicts `{"filename": str, "data": bytes}`,
          de-duplicated by (filename, byte length) so a PDF that shows up
          twice from MIME nesting quirks doesn't get counted twice.
    """
    attachments = []
    pdf_attachments = []

    def walk_parts(message):
        if message.is_multipart():
            for part in message.iter_parts() if hasattr(message, "iter_parts") else message.walk():
                if part is message:
                    continue
                yield from walk_parts(part)
        else:
            yield message

    for part in walk_parts(msg):
        try:
            filename = part.get_filename()
            decoded_name = _decode(filename) if filename else ""
            ctype = (part.get_content_type() or "").lower()
            disp = str(part.get("Content-Disposition") or "").lower()
            if decoded_name:
                attachments.append(decoded_name)
            is_pdf = ctype == "application/pdf" or (decoded_name and decoded_name.lower().endswith('.pdf'))
            if is_pdf:
                data = part.get_payload(decode=True)
                if data:
                    pdf_attachments.append({"filename": decoded_name or "documento.pdf", "data": data})
            elif ctype == 'message/rfc822':
                payload = part.get_payload()
                nested = []
                if isinstance(payload, list):
                    nested = payload
                elif payload is not None:
                    nested = [payload]
                for nested_msg in nested:
                    sub_att, sub_pdfs = _get_attachments(nested_msg)
                    attachments.extend(sub_att)
                    pdf_attachments.extend(sub_pdfs)
        except Exception:
            # One malformed MIME part shouldn't sink the whole message —
            # there are normally only a handful of parts per email anyway,
            # so we don't bother logging this to avoid noise. The message
            # still gets processed with whatever parts came through fine.
            continue

    # de-duplicate by filename+size
    seen = set()
    unique_pdfs = []
    for item in pdf_attachments:
        key = (item.get('filename') or '', len(item.get('data') or b''))
        if key in seen:
            continue
        seen.add(key)
        unique_pdfs.append(item)
    return attachments, unique_pdfs


def _discover_sent_mailboxes(mail: imaplib.IMAP4_SSL) -> List[str]:
    """Auto-detect the account's "Sent" folder(s) via IMAP LIST, since every provider names them differently.

    Different mail providers/languages call the Sent folder different
    things ("Sent", "Sent Items", "Enviados", ...), so this lists every
    folder and keeps whichever ones match a known sent-folder hint, then
    tacks on the hardcoded `SENT_MAILBOXES` fallbacks (deduplicated) so a
    folder that exists but didn't match our name heuristics still gets a
    shot.

    Args:
        mail: an authenticated `imaplib.IMAP4_SSL` connection.

    Returns:
        Ordered, deduplicated list of candidate sent-folder names to try.
        Falls back to `SENT_MAILBOXES` if the LIST command fails or comes
        back empty.
    """
    boxes = []
    try:
        status, data = mail.list()
        if status != "OK" or not data:
            return list(SENT_MAILBOXES)
        for raw in data:
            try:
                line = raw.decode(errors="ignore") if isinstance(raw, bytes) else str(raw)
            except Exception:
                line = str(raw)
            name = line.rsplit('"', 1)[-1].strip()
            if not name:
                parts = line.split(' "/" ')
                name = parts[-1].strip('" ') if parts else ''
            low = name.lower()
            if any(h in low for h in SENT_HINTS):
                boxes.append(name)
        for default in SENT_MAILBOXES:
            if default not in boxes:
                boxes.append(default)
    except Exception:
        logger.warning("Failed to LIST mailboxes for sent-folder discovery; using default fallback list.", exc_info=True)
        return list(SENT_MAILBOXES)
    seen = []
    for box in boxes:
        if box and box not in seen:
            seen.append(box)
    return seen or list(SENT_MAILBOXES)

def fetch_emails_since(
    mailboxes: Optional[List[str]] = None,
    max_messages: int = 2000,
    since_date: Optional[datetime.date] = None,
) -> List[Dict[str, Any]]:
    """Fetch and decode every message since a given date from the primary IMAP account.

    Connects once, selects each mailbox in turn, and searches with
    `SINCE <date>`. If `mailboxes` is exactly `SENT_MAILBOXES` (a sentinel
    for callers that only want sent folders), the folder list gets swapped
    out for `_discover_sent_mailboxes` auto-detection instead of the
    hardcoded names. If `mailboxes` is omitted entirely, discovered sent
    folders get appended to the default `MAILBOXES` list so both inbox and
    sent are covered without the caller needing to know provider-specific
    folder names.

    Args:
        mailboxes: list of mailbox names to search, or None for the default
            `MAILBOXES` (+ auto-discovered sent folders), or the
            `SENT_MAILBOXES` sentinel to search only auto-discovered sent
            folders.
        max_messages: cap on messages processed per mailbox (keeps the most
            recent `max_messages` by IMAP UID order if a mailbox has more).
        since_date: only fetch messages on/after this date; defaults to
            `app.config.START_DATE` (or Jan 1 of the current year if that's
            unparseable).

    Returns:
        List of message dicts, each with: mailbox, message_id, in_reply_to,
        date (parsed datetime or None), from, to, cc, subject, body,
        attachments (filenames), pdf_attachments (list of {filename, data}),
        pdf_bytes (list of raw PDF byte strings, parallel to pdf_attachments).

    Raises:
        RuntimeError: if IMAP_HOST/EMAIL_USER/EMAIL_PASS aren't configured.

    Notes:
        Per-message and per-mailbox fetch failures are swallowed (that
        message or mailbox just gets skipped) rather than aborting the
        whole sync — one malformed message or one unreadable mailbox
        shouldn't block fetching everything else. These aren't logged
        per-message on purpose: a mailbox can hold thousands of messages,
        and logging every transient fetch hiccup there would just drown out
        anything worth actually seeing.
    """
    if not IMAP_HOST or not EMAIL_USER or not EMAIL_PASS:
        raise RuntimeError("Falta IMAP_HOST / EMAIL_USER / EMAIL_PASS no .env")

    socket.setdefaulttimeout(20)
    mail = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=20)
    mail.login(EMAIL_USER, EMAIL_PASS)

    if since_date is not None:
        since = since_date
    else:
        try:
            y, m, d = [int(x) for x in START_DATE.split("-")]
            since = datetime.date(y, m, d)
        except Exception:
            logger.warning("Could not parse START_DATE %r; defaulting to Jan 1 of current year.", START_DATE)
            since = datetime.date(datetime.datetime.now().year, 1, 1)

    since_str = since.strftime("%d-%b-%Y")
    boxes = list(mailboxes or MAILBOXES)
    if mailboxes == SENT_MAILBOXES:
        boxes = _discover_sent_mailboxes(mail)
    elif mailboxes is None:
        discovered = _discover_sent_mailboxes(mail)
        for box in discovered:
            if box not in boxes:
                boxes.append(box)

    out = []
    try:
        for box in boxes:
            try:
                status, _ = mail.select(box)
                if status != "OK":
                    continue
                status, data = mail.search(None, f'(SINCE "{since_str}")')
                if status != "OK" or not data or not data[0]:
                    continue

                ids = data[0].split()
                if max_messages and len(ids) > max_messages:
                    ids = ids[-max_messages:]

                for eid in ids:
                    try:
                        status, msg_data = mail.fetch(eid, "(RFC822)")
                        if status != "OK" or not msg_data or not msg_data[0]:
                            continue

                        raw = msg_data[0][1]
                        if not raw:
                            continue
                        msg = email.message_from_bytes(raw)
                        attachments, pdf_attachments = _get_attachments(msg)

                        body = _get_body(msg)
                        to_value = _decode(msg.get("To"))
                        cc_value = _decode(msg.get("Cc"))
                        if not to_value:
                            to_value = _first_header(msg, FALLBACK_TO_HEADERS)
                        if not to_value:
                            to_value = _extract_body_recipients(body)

                        out.append({
                            "mailbox": box,
                            "message_id": msg.get("Message-ID"),
                            "in_reply_to": msg.get("In-Reply-To"),
                            "date": email.utils.parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else None,
                            "from": _decode(msg.get("From")),
                            "to": to_value,
                            "cc": cc_value,
                            "subject": _decode(msg.get("Subject")),
                            "body": body,
                            "attachments": attachments,
                            "pdf_attachments": pdf_attachments,
                            "pdf_bytes": [item.get("data") for item in pdf_attachments],
                        })
                    except Exception:
                        # Per-message loop (up to `max_messages`, potentially
                        # thousands) — intentionally not logged, see Notes above.
                        continue
            except Exception:
                logger.warning("Failed to fetch messages from mailbox %r; skipping it.", box, exc_info=True)
                continue
    finally:
        try:
            mail.logout()
        except Exception:
            logger.warning("IMAP logout failed (connection may already be closed).")
    return out


def fetch_sent_from_extra_accounts(
    max_messages: int = 2000,
    since_date: Optional[datetime.date] = None,
) -> List[Dict[str, Any]]:
    """Fetch sent-folder emails from every extra IMAP account configured (e.g. comercial@, info@).

    Some organizations route customer replies through shared mailboxes other
    than the primary sync account (`EMAIL_USER`), so this loops over
    `app.config.EXTRA_IMAP_USERS`/`EXTRA_IMAP_PASSES` and repeats the same
    sent-folder discovery + fetch logic as `fetch_emails_since` for each
    one, so orçamento tracking also picks up outbound replies sent from
    those accounts.

    Args:
        max_messages: cap on messages processed per mailbox per account.
        since_date: only fetch messages on/after this date; defaults as in
            `fetch_emails_since`.

    Returns:
        Combined list of message dicts (same shape as `fetch_emails_since`)
        across all configured extra accounts. Empty list if no extra
        accounts are configured, or if all of them fail to connect.

    Notes:
        A failure connecting to one extra account (bad password, network
        blip) only skips that account — it doesn't stop us fetching from
        the rest. Per-account connection failures ARE logged (there are
        usually only a handful of extra accounts), but per-message fetch
        failures within an account's mailbox aren't, for the same reason
        as in `fetch_emails_since`.
    """
    if not EXTRA_IMAP_USERS:
        return []

    if since_date is not None:
        since = since_date
    else:
        try:
            y, m, d = [int(x) for x in START_DATE.split("-")]
            since = datetime.date(y, m, d)
        except Exception:
            logger.warning("Could not parse START_DATE %r; defaulting to Jan 1 of current year.", START_DATE)
            since = datetime.date(datetime.datetime.now().year, 1, 1)

    since_str = since.strftime("%d-%b-%Y")
    all_emails = []

    for idx, user in enumerate(EXTRA_IMAP_USERS):
        password = EXTRA_IMAP_PASSES[idx] if idx < len(EXTRA_IMAP_PASSES) else None
        if not password:
            continue
        try:
            socket.setdefaulttimeout(20)
            mail = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=20)
            mail.login(user, password)
            boxes = _discover_sent_mailboxes(mail)
            try:
                for box in boxes:
                    try:
                        status, _ = mail.select(box)
                        if status != "OK":
                            continue
                        status, data = mail.search(None, f'(SINCE "{since_str}")')
                        if status != "OK" or not data or not data[0]:
                            continue
                        ids = data[0].split()
                        if max_messages and len(ids) > max_messages:
                            ids = ids[-max_messages:]
                        for eid in ids:
                            try:
                                status, msg_data = mail.fetch(eid, "(RFC822)")
                                if status != "OK" or not msg_data or not msg_data[0]:
                                    continue
                                raw = msg_data[0][1]
                                if not raw:
                                    continue
                                msg = email.message_from_bytes(raw)
                                attachments, pdf_attachments = _get_attachments(msg)
                                body = _get_body(msg)
                                to_value = _decode(msg.get("To"))
                                cc_value = _decode(msg.get("Cc"))
                                if not to_value:
                                    to_value = _first_header(msg, FALLBACK_TO_HEADERS)
                                if not to_value:
                                    to_value = _extract_body_recipients(body)
                                all_emails.append({
                                    "mailbox": box,
                                    "message_id": msg.get("Message-ID"),
                                    "in_reply_to": msg.get("In-Reply-To"),
                                    "date": email.utils.parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else None,
                                    "from": _decode(msg.get("From")),
                                    "to": to_value,
                                    "cc": cc_value,
                                    "subject": _decode(msg.get("Subject")),
                                    "body": body,
                                    "attachments": attachments,
                                    "pdf_attachments": pdf_attachments,
                                    "pdf_bytes": [item.get("data") for item in pdf_attachments],
                                })
                            except Exception:
                                # Per-message loop — not logged, see Notes above.
                                continue
                    except Exception:
                        logger.warning("Failed to fetch messages from mailbox %r for account %r; skipping it.", box, user, exc_info=True)
                        continue
            finally:
                try:
                    mail.logout()
                except Exception:
                    logger.warning("IMAP logout failed for account %r (connection may already be closed).", user)
        except Exception:
            logger.warning("Failed to connect/log in to extra IMAP account %r; skipping this account.", user, exc_info=True)
            continue

    return all_emails


FALLBACK_TO_HEADERS = [
    "Delivered-To", "Envelope-To", "X-Original-To", "X-Envelope-To", "Apparently-To", "Reply-To"
]


def _first_header(msg: email.message.Message, names: List[str]) -> str:
    """Return the first present header value (decoded) among a list of candidate header names.

    Used as a fallback when the standard "To" header is missing/empty —
    some providers/forwarders stash delivery info under other headers
    instead.

    Args:
        msg: a parsed `email.message.Message`.
        names: header names to try, in priority order.

    Returns:
        Decoded value of the first header found, or "" if none are present.
    """
    for name in names:
        value = msg.get(name)
        if value:
            return _decode(value)
    return ""


def _extract_body_recipients(text: str) -> str:
    """Last-resort recipient extraction: scan the body text for "To:"/"Para:"/mailto: patterns.

    Used when there's no usable "To" header (or fallback header) at all —
    some forwarded/plain-text emails only mention the recipient inline in
    the body itself.

    Args:
        text: the email body text to scan.

    Returns:
        Comma-joined string of every recipient-like match found (could be
        several, could be ""). Not deduplicated — callers treat this as a
        best-effort display string, not a structured list.
    """
    if not text:
        return ""
    patterns = [
        r'(?im)^\s*(?:to|para|destinat[aá]rio)\s*:\s*(.+)$',
        r'(?im)^\s*mailto:([^\s>]+@[^\s>]+)',
    ]
    found = []
    for pat in patterns:
        for m in re.finditer(pat, text):
            value = (m.group(1) or '').strip()
            if value:
                found.append(value)
    return ', '.join(found)
