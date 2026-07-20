"""
================================================================================
MODULE: nef_parser
================================================================================
Responsibility:
    The pure text-parsing layer for supplier purchase-order PDFs ("NEF" —
    Nota de Encomenda a Fornecedor). Given plain text already pulled out of
    a PDF (see app.pdf_text), it extracts the fields a NEF document should
    have: our own NEF reference number, supplier name/NIF/email/phone/
    address, document number/date, total amount, and line items. It has no
    idea about email, the database, or IMAP — deciding *whether* a document
    even counts as a valid NEF in the first place is app.nef_sync's job,
    which calls into this module's extraction helpers to do it.

Data flow:
    plain text (from app.pdf_text.pdf_to_text) -> app.nef_parser.parse_nef_text()
    -> structured dict {nef_ref, supplier_name, supplier_nif, ..., items}
    -> consumed by app.nef_sync to build NefSupplier/NefDocument/NefItem rows.

Depends on:
    - app.nef_suppliers_seed (KNOWN_SUPPLIER_ALIASES, for supplier name
      normalization)

Exposes:
    normalize_nef_ref(), is_valid_nef_ref(), guess_supplier_name(),
    extract_items(), parse_nef_text(), plus the OWN_TOKENS /
    DISCARD_DOC_TOKENS constants used by app.nef_sync's classification logic.

Project: Zentrion CRM — portfolio/demo project
================================================================================

Note: OWN_TOKENS below (our own company's fictional name/address/NIF/phone
fragments) is deliberately fictionalized placeholder data for this
portfolio demo — it's how the parser recognizes "this is our own company"
in a supplier document, so it can tell issuer from customer. Please don't
touch these values; they just need documenting, not "fixing".
"""
import re
from typing import Any, Dict, List, Optional, Tuple

OWN_TOKENS = [
    "ZENTRION", "TIAGO RAMOS", "TIAGO MANUEL RAMOS COSTA", "MARTA FERREIRA",
    "RUA DAS OLIVEIRAS", "RUA CENTRAL 12", "VALE FORMOSO", "ZENTRION LDA", "UNIPESSOAL LDA",
    "GERAL@ZENTRION-DEMO.PT", "MERCADO MUNICIPAL DE VALE FORMOSO"
]
DISCARD_DOC_TOKENS = [
    "CREDITO AGRICOLA", "CRÉDITO AGRÍCOLA", "NOS ", "EDP", "FATURA", "FACTURA",
    "RECIBO", "EXTRATO", "AVISO", "DEBITO DIRETO", "DÉBITO DIRETO", "IBAN", "SEGURO"
]
from app.nef_suppliers_seed import KNOWN_SUPPLIER_ALIASES

SUPPLIER_SUFFIXES = [
    "LDA", "LDA.", "S.A", "S.A.", "SA", "SL", "S.L.", "SARL", "SRL", "GMBH", "SAS", "BV", "B.V.", "LTD", "INC"
]


def _clean(s: str) -> str:
    """Collapse whitespace runs to single spaces and strip the ends."""
    return " ".join((s or "").split())


def _norm_upper(s: str) -> str:
    """`_clean` a string and uppercase it — our standard form for token/keyword matching."""
    return _clean(s).upper()


def _flatten_spaces(s: str) -> str:
    """Collapse ALL whitespace (including newlines) in a string to single spaces.

    Unlike `_clean`, this also merges across line breaks. We run this before
    label-based regex extraction (e.g. "Morada: ...") since the labeled
    value might get visually wrapped across multiple PDF text lines.
    """
    return re.sub(r"\s+", " ", s or " ").strip()


NEF_REF_RE = re.compile(r"\bNEF\s*(W?)\s*(20\d{2})\s*/\s*(\d+)\b", re.I)


def normalize_nef_ref(value: str) -> str:
    """Find the first NEF reference in a string and normalize it to "NEF [W]YYYY/N".

    Args:
        value: any text that might contain a NEF reference (header,
            filename, body snippet). Tolerates variable spacing around
            "NEF", the optional "W" prefix, and the slash (e.g. "NEF  W 2026
            / 07").

    Returns:
        Canonical string like "NEF 2026/7" or "NEF W2026/7", or "" if no
        NEF reference pattern turns up.
    """
    m = NEF_REF_RE.search(value or "")
    if not m:
        return ""
    prefix = (m.group(1) or "").upper()
    year = m.group(2)
    num = int(m.group(3))
    return "NEF {}{}/{}".format(prefix, year, num)


def is_valid_nef_ref(value: str) -> bool:
    """True if `value` contains a recognizable NEF reference pattern."""
    return bool(normalize_nef_ref(value))


def _looks_own_company(line: str) -> bool:
    """True if `line` mentions any of our own company's identifying tokens (OWN_TOKENS)."""
    up = _norm_upper(line)
    return any(tok in up for tok in OWN_TOKENS)



COUNTRY_STOPWORDS = [
    "PORTUGAL", "SPAIN", "ESPANA", "ESPAÑA", "FRANCE", "FRANCA", "FRANÇA", "GERMANY",
    "DEUTSCHLAND", "ALEMANHA", "BULGARIA", "BULGÁRIA", "CANADA", "CANADÁ", "UNITED KINGDOM",
    "REINO UNIDO", "HUNGRIA", "AMESTERDAO", "AMESTERDÃO"
]


def _strip_accents_simple(s: str) -> str:
    """Strip common Portuguese/Spanish accents via a fixed replacement table (not full Unicode NFD)."""
    repl = [("á", "a"), ("à", "a"), ("ã", "a"), ("â", "a"), ("ä", "a"),
            ("é", "e"), ("ê", "e"), ("ë", "e"),
            ("í", "i"), ("ï", "i"),
            ("ó", "o"), ("ô", "o"), ("õ", "o"), ("ö", "o"),
            ("ú", "u"), ("ü", "u"), ("ç", "c"), ("ñ", "n")]
    out = s or ""
    for a, b in repl:
        out = out.replace(a, b).replace(a.upper(), b.upper())
    return out


def _norm_match(s: str) -> str:
    """Normalize a string for fuzzy alias matching: uppercase, de-accent, punctuation -> space, collapse."""
    txt = _strip_accents_simple(_norm_upper(s))
    txt = re.sub(r"[^A-Z0-9]+", " ", txt)
    return _clean(txt)


def _known_supplier_pairs() -> List[Tuple[str, str]]:
    """Flatten KNOWN_SUPPLIER_ALIASES into (normalized_alias, canonical_name) pairs, longest alias first.

    Sorting by descending alias length means `_match_known_supplier`'s
    substring search prefers the more specific alias (e.g. it'll match
    "C.P.A. ADESIVOS LTD" before it gets a chance to match the shorter,
    more generic "ADESIVOS").

    Returns:
        List of (normalized alias, canonical supplier name) tuples, sorted
        by alias length descending then canonical name ascending.
    """
    pairs: List[Tuple[str, str]] = []
    for canon, aliases in KNOWN_SUPPLIER_ALIASES.items():
        all_aliases = [canon] + list(aliases or [])
        for alias in all_aliases:
            norm_alias = _norm_match(alias)
            if norm_alias:
                pairs.append((norm_alias, canon))
    pairs.sort(key=lambda item: (-len(item[0]), item[1]))
    return pairs


KNOWN_SUPPLIER_PAIRS = _known_supplier_pairs()


def _match_known_supplier(text: str) -> str:
    """Find the first known supplier alias that appears as a whole word/phrase in `text`.

    Args:
        text: any text to search (document text, a candidate supplier line,
            sender address, etc).

    Returns:
        The canonical supplier name if any alias from `KNOWN_SUPPLIER_PAIRS`
        matches, else "".
    """
    hay = " " + _norm_match(text) + " "
    for alias, canon in KNOWN_SUPPLIER_PAIRS:
        if (" " + alias + " ") in hay:
            return canon
    return ""


def _generic_company_cleanup(line: str) -> str:
    """Strip the usual noise from a candidate supplier-name line: labels, separators, addresses, dates.

    Runs on any line being considered as a possible supplier name before
    it's scored/matched, so trailing junk like "Fornecedor: Acme Lda --- NIF
    123456789" collapses down to just "Acme Lda".

    Args:
        line: a raw candidate line of text.

    Returns:
        Cleaned line, truncated to 120 characters.
    """
    cleaned = _clean(line)
    cleaned = re.sub(r"^Fornecedor\s*[:\-]?\s*", "", cleaned, flags=re.I)
    cleaned = re.split(r"\s+-{2,}\s+|\s+---+\s+|\s+[–—-]\s+", cleaned)[0]
    cleaned = re.split(r"(?:NIF|VAT|MORADA|TEL|EMAIL|WWW|PAGE|PAGINA|PÁGINA|DATA|MOEDA)", cleaned, flags=re.I)[0]
    cleaned = re.sub(r"(?:" + "|".join(COUNTRY_STOPWORDS) + r").*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\b\d{4}-\d{2}-\d{2}\b$", "", cleaned).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.;:-")
    return cleaned[:120]

def _looks_bad_supplier_line(line: str) -> bool:
    """Quick filter: True if `line` is clearly NOT a supplier name (our own company, doc metadata, an address, etc).

    Used to throw out obviously-wrong candidate lines before they reach
    `guess_supplier_name`'s fallback line-scanning path — cheaper and more
    reliable than trying to positively identify a company name from
    scratch.

    Args:
        line: a raw or cleaned candidate line of text.

    Returns:
        True if the line should be excluded from supplier-name candidates
        (blank, our own company, a discard-listed document type token, a
        metadata/label line, a reference/date/ID-looking token, starts with
        a digit, or looks like a street address).
    """
    up = _norm_upper(line)
    if not up:
        return True
    if _looks_own_company(up):
        return True
    if any(tok in up for tok in DISCARD_DOC_TOKENS):
        return True
    if any(tok in up for tok in [
        "UTILIZADOR", "ID OPERAÇÃO", "EMITIDO A", "PAGE ", "PAG.", "VAT", "CUSTOMER",
        "ORDER", "ENCOMENDA", "NEF 2026/", "WWW.", "HTTP", "TEL", "FAX", "EMAIL", "E-MAIL"
    ]):
        return True
    if re.match(r"^(NEF\s*\d{4}/\d+|\d{2}[/-]\d{2}[/-]\d{4}|\d{4,}|[+/A-Za-z0-9]{20,})$", up):
        return True
    if re.match(r"^\d", up):
        return True
    if re.search(r"\b(RUA|AV\.?|AVENIDA|TRAVESSA|LARGO|PRACETA|ZONE|ZONA|PARQUE|POLIGONO|POLÍGONO|CP-|\d{4}-\d{3})\b", up):
        return True
    return False


def _extract_labeled_block(flat_text: str, label: str, end_labels: List[str]) -> str:
    """Grab the text after a "Label:" marker, up to the next known end-label (or end of string).

    A generic helper for pulling a single labeled field (e.g. "Morada:
    ...") out of already-flattened (newline-free) document text, so we
    don't need a bespoke regex per label.

    Args:
        flat_text: document text with newlines already flattened to spaces
            (see `_flatten_spaces`).
        label: the field label to search for (e.g. "Morada").
        end_labels: other label words that mark the end of this field's
            value, if hit first.

    Returns:
        The cleaned value between `label` and the next `end_labels` match,
        or "" if `label` isn't found.
    """
    flat = _flatten_spaces(flat_text)
    end_re = "|".join([re.escape(x) for x in end_labels])
    pat = r"(?:^|\b)" + re.escape(label) + r"\s*[:\-]?\s*(.+?)(?=\b(?:" + end_re + r")\b|$)"
    m = re.search(pat, flat, re.I)
    return _clean(m.group(1)) if m else ""


def _extract_nef_ref(text: str) -> str:
    """Find and normalize our own NEF reference number inside a document's text.

    Tries progressively wider search windows, most reliable first: a
    window around the "NOTA DE ENCOMENDA A FORNECEDOR" title (best bet,
    since that's where our own header states its NEF number), then the
    first 25 lines, then the first 2500 characters, then the whole document
    as a last resort. Stopping at the first window that matches keeps us
    from accidentally grabbing an unrelated "NEF 2026/N" mention further
    down the document (e.g. inside an item description).

    Args:
        text: full document text.

    Returns:
        Canonical NEF reference string (see `normalize_nef_ref`), or "" if
        none found anywhere.
    """
    source = text or ""
    header_regions = []
    marker = re.search(r"NOTA\s+DE\s+ENCOMENDA\s+A\s+FORNECEDOR", source, re.I)
    if marker:
        start = max(0, marker.start() - 120)
        end = min(len(source), marker.end() + 900)
        header_regions.append(source[start:end])
    header_regions.append("\n".join(source.splitlines()[:25]))
    header_regions.append(source[:2500])
    header_regions.append(source)
    for region in header_regions:
        nef_ref = normalize_nef_ref(region)
        if nef_ref:
            return nef_ref
    return ""

def guess_supplier_name(text: str) -> str:
    """Guess the supplier's company name from a NEF document's text.

    Tries these, in order, and stops at the first one that works:
    1. A direct known-alias match against the whole document — cheapest and
       most reliable when the supplier's already in
       `KNOWN_SUPPLIER_ALIASES`.
    2. Whatever comes right after a "Fornecedor:" label, cleaned up — the
       clearest signal a NEF document can give, when it's there. We check
       matches in reverse order so a later, more specific "Fornecedor:"
       mention (closer to the line-item table) wins over an earlier one
       (e.g. one sitting in a letterhead).
    3. A scored fallback over the first 100 lines: clean each candidate
       line, drop it if `_looks_bad_supplier_line` says so, then score what's
       left (legal-form suffix like "LDA"/"GMBH", multi-word, has letters,
       reasonable length) — the highest scorer wins.
    4. Last resort, no scoring: just take the first line that isn't
       obviously bad.

    Args:
        text: full document text.

    Returns:
        The canonical supplier name (via `_match_known_supplier` if we
        recognize it) or a best-effort cleaned company name string, or
        "Fornecedor não identificado" if nothing usable turned up at all.
    """
    matched = _match_known_supplier(text)
    if matched:
        return matched

    flat = _flatten_spaces(text)
    matches = re.findall(r"\bFornecedor\b\s*[:\-]?\s*(.+?)(?=\bMorada\b|\bNIF\b|\bQtd\.?\b|\bCódigo\b|\bCodigo\b|\bPágina\b|\bPage\b|\bData\b|\bMoeda\b)", flat, re.I)
    for labeled in reversed(matches):
        labeled = _generic_company_cleanup(labeled)
        if labeled and not _looks_own_company(labeled) and not re.search(r"\bNEF\s*\d{4}/\d+\b", labeled, re.I):
            known = _match_known_supplier(labeled)
            return known or labeled

    lines = [_clean(line) for line in (text or "").splitlines()]
    candidates: List[Tuple[int, str]] = []
    for line in lines[:100]:
        if _looks_bad_supplier_line(line):
            continue
        cleaned_line = _generic_company_cleanup(line)
        if not cleaned_line or _looks_bad_supplier_line(cleaned_line):
            continue
        known = _match_known_supplier(cleaned_line)
        if known:
            return known
        up = _norm_upper(cleaned_line)
        score = 0
        if any(sfx in up for sfx in SUPPLIER_SUFFIXES):
            score += 5
        if len(up.split()) >= 2:
            score += 2
        if re.search(r"[A-ZÁÀÃÂÉÊÍÓÔÕÚÇ]{3,}", up):
            score += 1
        if len(up) <= 80:
            score += 1
        if re.search(r"\b(?:GMBH|S\.?L\.?|LDA\.?|S\.?A\.?|BV|LTD|INC)\b", up):
            score += 2
        candidates.append((score, cleaned_line))

    if candidates:
        candidates.sort(key=lambda x: (-x[0], len(x[1])))
        best = candidates[0][1][:120]
        known = _match_known_supplier(best)
        return known or best

    for line in lines:
        line = _generic_company_cleanup(line)
        if line and not _looks_bad_supplier_line(line):
            known = _match_known_supplier(line)
            return known or line[:120]
    return "Fornecedor não identificado"


def _extract_doc_number(text: str) -> str:
    """Extract a document number: our own NEF ref if we have one, else a generic order-confirmation pattern.

    Args:
        text: full document text.

    Returns:
        The NEF reference if present (see `_extract_nef_ref`), else the
        first match of an "ORDER CONFIRMATION N°..." or "DOCUMENTO: ..."
        style pattern, else "".
    """
    nef_ref = _extract_nef_ref(text)
    if nef_ref:
        return nef_ref
    patterns = [
        r"ORDER\s+CONFIRMATION\s+N[º°]?\s*([A-Z0-9./_-]+)",
        r"DOCUMENTO\s*[:#-]?\s*([A-Z0-9./_-]{4,})",
    ]
    for ptn in patterns:
        m = re.search(ptn, text or "", re.I)
        if m:
            return _clean(m.group(1))
    return ""

def _extract_order_ref(text: str) -> str:
    """Grab the customer's own order reference ("Your Order: ..." / "Ref. cliente: ...") if it's there."""
    for pat in [r"Your\s+Order:\s*([^\n]+)", r"Ref\.?\s*cliente\s*[:#-]?\s*([^\n]+)"]:
        m = re.search(pat, text or "", re.I)
        if m:
            return _clean(m.group(1))
    return ""


def _extract_date(text: str) -> str:
    """Extract the document date: a "Data:"-labeled value if there is one, else the first bare date pattern.

    Args:
        text: full document text.

    Returns:
        Date string in whatever format it was found (ISO "YYYY-MM-DD" or
        "DD/MM/YYYY"/"DD-MM-YYYY"), or "" if no date pattern matches.
    """
    flat = _flatten_spaces(text)
    m = re.search(r"\bData\b\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})", flat, re.I)
    if m:
        return m.group(1)
    for pat in [r"\b(\d{4}-\d{2}-\d{2})\b", r"\b(\d{1,2}/\d{1,2}/\d{4})\b", r"\b(\d{1,2}-\d{1,2}-\d{4})\b"]:
        m = re.search(pat, text or "")
        if m:
            return m.group(1)
    return ""


def _normalize_money(value: str) -> str:
    """Normalize a money string in mixed European/US notation down to a plain "1234.56" decimal string.

    Handles the ambiguous thousands/decimal separator cases: if both ','
    and '.' show up, whichever comes last is treated as the decimal
    separator (European "1.234,56" vs US "1,234.56"). If only ',' shows up,
    it's treated as a decimal point only when exactly 2 digits follow it
    (",56"), otherwise it's a thousands separator we strip out.

    Args:
        value: raw money string, possibly with a "€" symbol and/or
            thousands separators.

    Returns:
        Plain decimal string (e.g. "1234.56"), or "" if nothing numeric
        survives the cleanup.
    """
    val = _clean(value).replace("€", "")
    val = re.sub(r"[^0-9,.-]", "", val)
    if not val:
        return ""
    if "," in val and "." in val:
        if val.rfind(",") > val.rfind("."):
            val = val.replace(".", "").replace(",", ".")
        else:
            val = val.replace(",", "")
    elif "," in val:
        if re.search(r",\d{2}$", val):
            val = val.replace(".", "").replace(",", ".")
        else:
            val = val.replace(",", "")
    parts = val.split(".")
    if len(parts) > 2:
        val = "".join(parts[:-1]) + "." + parts[-1]
    return val.strip(".-")


def _money_candidates_from_line(line: str) -> List[str]:
    """Find every money-looking number substring in a line (European or 2-decimal US notation)."""
    clean = _clean(line)
    return re.findall(r"\d{1,3}(?:[\s.]\d{3})*(?:,\d{2})|\d+[\.,]\d{2}", clean)


def _extract_total(text: str) -> str:
    """Extract the document's total, trusting a strong "TOTAL"-style marker over a plain numeric guess.

    Scans upward from the bottom of the document (totals are conventionally
    near the end), over the last 120 non-empty lines, in three tiers:
    (1) a line with a "strong" total marker like "TOTAL A PAGAR"/"TOTAL
    LÍQUIDO" — the last matching positive amount on that line wins;
    (2) if nothing there, a line with the weaker "VALOR SEM IVA" marker;
    (3) if still nothing, a proximity search for the marker word anywhere
    in the tail text, looking for a money pattern within ~260 chars after
    it. As an absolute last resort, we just return the single largest
    positive money-looking number in the last 50 lines, on the assumption
    the total is usually the biggest figure on an invoice/order page.

    We deliberately exclude lines/markers like "TOTAL IVA" and "DESCONTOS"
    so the VAT amount or a discount line doesn't get mistaken for the grand
    total.

    Args:
        text: full document text.

    Returns:
        Normalized decimal string (see `_normalize_money`), or "" if no
        plausible total turned up.
    """
    lines = [_clean(l) for l in (text or '').splitlines() if _clean(l)]
    if not lines:
        return ""

    strong_markers = [
        "TOTAL LIQUIDO", "TOTAL LÍQUIDO", "TOTAL A PAGAR", "TOTAL TO PAY",
        "TOTAL FINAL", "MONTANTE TOTAL", "NET TOTAL", "TOTAL", "VALOR TOTAL",
        "TOTAL AMOUNT", "TOTAL EUR", "TOTAL C/IVA", "TOTAL COM IVA"
    ]
    fallback_markers = ["VALOR SEM IVA"]
    exclude_markers = ["TOTAL IVA", "DESCONTOS", "TAXA", "BASE TRIBUT"]

    def _as_positive(value: str) -> Optional[str]:
        """Give back the normalized money string if it parses as a positive number, else None."""
        normalized = _normalize_money(value)
        if not normalized:
            return None
        try:
            if float(normalized) > 0:
                return normalized
        except Exception:
            return normalized
        return None

    tail_lines = lines[-120:]
    for line in reversed(tail_lines):
        up = _norm_upper(line)
        if any(marker in up for marker in exclude_markers):
            continue
        if any(marker in up for marker in strong_markers):
            positives = [x for x in (_as_positive(n) for n in _money_candidates_from_line(line)) if x]
            if positives:
                return positives[-1]

    for line in reversed(tail_lines):
        up = _norm_upper(line)
        if any(marker in up for marker in fallback_markers):
            positives = [x for x in (_as_positive(n) for n in _money_candidates_from_line(line)) if x]
            if positives:
                return positives[-1]

    tail = "\n".join(tail_lines)
    for marker in strong_markers + fallback_markers:
        positions = [m.start() for m in re.finditer(re.escape(marker), tail.upper())]
        for pos in reversed(positions):
            snippet = tail[pos:pos+260]
            positives = [x for x in (_as_positive(n) for n in _money_candidates_from_line(snippet)) if x]
            if positives:
                return positives[-1]

    numeric_tail = []
    for line in tail_lines[-50:]:
        up = _norm_upper(line)
        if any(marker in up for marker in ["TOTAL IVA", "DESCONTOS"]):
            continue
        for x in _money_candidates_from_line(line):
            normalized = _normalize_money(x)
            try:
                val = float(normalized)
                if val > 0:
                    numeric_tail.append((val, normalized))
            except Exception:
                pass
    if numeric_tail:
        numeric_tail.sort(key=lambda item: item[0])
        return numeric_tail[-1][1]
    return ""

def _extract_nif(text: str, supplier_name: Optional[str] = None) -> str:
    """Extract the supplier's NIF/VAT number, looking near the supplier name/label first.

    Narrows the search to a ~24-line window starting at the first line
    that mentions "FORNECEDOR" or the supplier's own name (if we know it),
    so we don't accidentally pick up our own company's NIF (explicitly
    filtered out below anyway) or some unrelated NIF sitting elsewhere in
    the document. Falls back to the whole flattened document if that
    window comes up empty.

    Args:
        text: full document text.
        supplier_name: already-guessed supplier name, if available, used to
            help locate the right region of the document.

    Returns:
        The first NIF/VAT number found (as written, not normalized) that
        isn't our own company's placeholder NIF, or "" if none found.
    """
    lines = [_clean(l) for l in (text or '').splitlines() if _clean(l)]
    start = 0
    supplier_up = _norm_upper(supplier_name or '')
    for idx, line in enumerate(lines):
        up = _norm_upper(line)
        if 'FORNECEDOR' in up or (supplier_up and supplier_up in up):
            start = idx
            break
    region = ' '.join(lines[start:start+24])
    patterns = [r"\bNIF\b\s*[:#-]?\s*([A-Z]{0,2}\d{8,12})\b", r"\bVAT\s*(?:NUMBER)?\s*[:#-]?\s*([A-Z]{0,2}\d{8,12})\b"]
    for source in [region, _flatten_spaces(text)]:
        for pat in patterns:
            for nif in re.findall(pat, source, re.I):
                nif = _clean(nif)
                digits_only = re.sub(r"\D", "", nif)
                if nif == 'PT500123456' or digits_only == '500123456':
                    continue
                return nif
    return ""

def _extract_email(text: str) -> str:
    """Grab the first non-Zentrion email address found in the document text."""
    emails = re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text or "", re.I)
    for e in emails:
        up = e.upper()
        if "ZENTRION" in up:
            continue
        return e
    return ""


def _extract_phone(text: str) -> str:
    """Extract the supplier's phone number, filtering out our own number and the supplier's NIF digits repeating.

    Args:
        text: full document text.

    Returns:
        The first plausible phone number (>= 9 digits) that isn't one of
        our own company's placeholder numbers, a date pretending to be a
        phone number, or the supplier's NIF digits showing up again — or ""
        if nothing plausible turns up.
    """
    flat = _flatten_spaces(text)
    supplier_nif = _extract_nif(text)
    phones = re.findall(r"(?:\+\d{2,3}\s*)?(?:\d[\s.-]?){8,15}", flat)
    for p in phones:
        clean = _clean(p)
        digits = re.sub(r"\D", "", clean)
        if not clean or len(digits) < 9:
            continue
        if clean in ["2026-01-12", "2026-03-16"]:
            continue
        if supplier_nif and supplier_nif.endswith(digits):
            continue
        if any(x in digits for x in ["210000011", "910000022", "960000033", "930000044", "500123456", "500123456000001"]):
            continue
        return clean
    return ""


def _extract_address(text: str, supplier_name: str) -> str:
    """Extract the supplier's address: a "Morada:" label if there is one, else scan for street/city markers.

    Args:
        text: full document text.
        supplier_name: already-guessed supplier name, used to anchor where
            the address block probably starts in the fallback line scan.

    Returns:
        Comma-joined address fragment (up to 3 lines), truncated to 255
        characters, or "" if nothing address-like turned up.
    """
    flat = _flatten_spaces(text)
    labeled = _extract_labeled_block(flat, "Morada", ["NIF", "Qtd.", "Qtd", "Código", "Codigo", "Página", "Page", "Data", "Moeda"])
    if labeled and not _looks_own_company(labeled):
        return labeled[:255]

    lines = [_clean(line) for line in (text or "").splitlines()]
    addr_parts = []
    started = False
    for line in lines[:120]:
        up = _norm_upper(line)
        if _looks_own_company(up):
            continue
        if supplier_name and supplier_name.upper() in up:
            started = True
            continue
        if re.search(r"\b(RUA|AV\.?|AVENIDA|TRAVESSA|LARGO|PRACETA|ZONE|ZONA|PARQUE|POLIGONO|POLÍGONO|MONT|SAINT|LISBOA|PORTO|MADRID|BARCELONA|FRANCE|ESPAÑA|ESPANA|PORTUGAL|SPAIN|GERMANY|DEUTSCHLAND|\d{4}-\d{3}|F\s?\d{5})\b", up):
            addr_parts.append(line)
            started = True
            if len(addr_parts) >= 3:
                break
        elif started and addr_parts and not any(tok in up for tok in ["TEL", "EMAIL", "WWW", "VAT", "NIF"]):
            addr_parts.append(line)
            if len(addr_parts) >= 3:
                break
    return ", ".join(addr_parts[:3])[:255]


def extract_items(text: str) -> List[Dict[str, Any]]:
    """Parse line items out of a NEF document's text, keyed off a leading item-code pattern.

    Items in these documents are laid out as a code line (e.g. "AB1234-X")
    followed by loosely-ordered description/quantity/price/amount lines,
    running until either the next item code or a known trailing section
    marker ("Comments:", "Carrier /", "Lines Amount"). Quantity, price, and
    amount are picked up positionally — first qty-shaped token, then the
    next price-shaped token, then the next amount-shaped token — rather
    than by column position, since PDF text extraction doesn't preserve
    table columns. Anything that doesn't match one of those shapes just
    gets folded into the description.

    Args:
        text: full document text.

    Returns:
        List of item dicts: {ref, descricao, quantidade, preco, valor,
        localizacao}. `localizacao` is always "" here — this parser has no
        location data to pull from, that gets filled in elsewhere if at all.
    """
    lines = [_clean(l) for l in (text or "").splitlines()]
    lines = [l for l in lines if l]
    items: List[Dict[str, Any]] = []
    code_re = re.compile(r"^[A-Z]{2,5}\d{2,}[A-Z0-9-]*$")
    i = 0
    while i < len(lines):
        if code_re.match(lines[i]):
            ref = lines[i]
            desc_parts = []
            qty = ""
            price = ""
            amount = ""
            i += 1
            while i < len(lines):
                line = lines[i]
                if code_re.match(line) or line.startswith("Comments:") or line.startswith("Carrier /") or line.startswith("Lines Amount"):
                    break
                if not qty and re.match(r"^\d+(x\d+|UNI|UN|PCS)?$", line, re.I):
                    qty = line
                elif qty and not price and re.match(r"^\d+[\.,]\d{2,3}\s*€?$", line):
                    price = line.replace('€', '').strip().replace(',', '.')
                elif qty and price and not amount and re.match(r"^\d+[\.,]\d{2}\s*€?$", line):
                    amount = line.replace('€', '').strip().replace(',', '.')
                else:
                    desc_parts.append(line)
                i += 1
            items.append({
                "ref": ref,
                "descricao": " ".join(desc_parts).strip(),
                "quantidade": qty,
                "preco": price,
                "valor": amount,
                "localizacao": "",
            })
            continue
        i += 1
    return items


def parse_nef_text(text: str) -> Dict[str, Any]:
    """Run the full field-extraction pipeline over a NEF document's text.

    This is the one public entry point of the module — it wires together
    every `_extract_*` helper plus `guess_supplier_name` and `extract_items`
    into the structured dict that `app.nef_sync` persists as a NefDocument
    (+ NefSupplier + NefItem rows).

    Args:
        text: full document text (from `app.pdf_text.pdf_to_text`).

    Returns:
        Dict with keys: nef_ref, supplier_name, supplier_nif, supplier_email,
        supplier_phone, supplier_address, document_number, document_date,
        customer_order_ref, total_amount, items (list), raw_text.
    """
    supplier_name = guess_supplier_name(text)
    return {
        "nef_ref": _extract_nef_ref(text),
        "supplier_name": supplier_name,
        "supplier_nif": _extract_nif(text, supplier_name),
        "supplier_email": _extract_email(text),
        "supplier_phone": _extract_phone(text),
        "supplier_address": _extract_address(text, supplier_name),
        "document_number": _extract_doc_number(text),
        "document_date": _extract_date(text),
        "customer_order_ref": _extract_order_ref(text),
        "total_amount": _extract_total(text),
        "items": extract_items(text),
        "raw_text": text or "",
    }
