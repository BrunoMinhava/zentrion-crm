"""
================================================================================
MODULE: ref_extractor
================================================================================
Responsibility:
    Finds and normalizes "OR_YYYY/N" (orçamento) and "FTYYYY/N" (fatura)
    reference numbers inside free-form text — email subjects/bodies,
    filenames, whatever. This is the tokenizer email-sync and NEF-sync both
    lean on to link inbound/outbound messages back to a specific Orcamento
    record.

Data flow:
    email subject/body/filename text -> app.ref_extractor.extract_or() /
    extract_ft() / extract_ref_any() -> normalized "OR_YYYY/N" or "FTYYYY/N"
    string -> used as a lookup key against app.models.Orcamento.referencia

Depends on:
    - app.config (REF_YEAR)

Exposes:
    normalize_or(), normalize_ft(), extract_or(), extract_all_or(),
    extract_ft(), extract_ref_any()

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import re
from typing import List, Optional

from app.config import REF_YEAR

SEP = r"[\s_\-]*"
NUM_SEP = r"[\s_\-]*[\/-][\s_\-]*|[\s_\-]+"
# We keep OR and FT as two separate regexes instead of one combined pattern,
# because they're not quite symmetric: "OR" (orçamento) also accepts a
# spelled-out "Orçamento"/"Orcamento" prefix that "FT" (fatura) never uses.
# Splitting them keeps each one simple to read, and lets callers ask for
# exactly the kind they want (extract_or / extract_ft) or just try both
# (extract_ref_any) without one regex trying to do double duty.
# Matches: OR_2026/336  OR 2026/336  Orçamento 2026/336  Orcamento 2026/336
OR_RE = re.compile(
    rf"\bOR(?:[çc]?amento\s+)?{SEP}{REF_YEAR}(?:{NUM_SEP})(\d+)\b",
    re.IGNORECASE,
)
FT_RE = re.compile(rf"\bFT{SEP}{REF_YEAR}(?:{NUM_SEP})(\d+)\b", re.IGNORECASE)


def normalize_or(num: str) -> str:
    """Turn a bare orçamento number into the canonical "OR_YYYY/N" string."""
    return f"OR_{REF_YEAR}/{int(num)}"


def normalize_ft(num: str) -> str:
    """Turn a bare fatura number into the canonical "FTYYYY/N" string."""
    return f"FT{REF_YEAR}/{int(num)}"


def extract_or(*texts: str) -> Optional[str]:
    """Find the first orçamento reference across the given text fragments.

    Args:
        *texts: any number of text fragments (subject, body, filename, ...).
            Falsy ones are skipped, the rest get joined with spaces before
            matching — so a reference is still found even if it's split
            across fragments, as long as it isn't split across a fragment
            boundary itself.

    Returns:
        Normalized "OR_YYYY/N" string for the first match, or None if no
        orçamento reference turns up.
    """
    blob = " ".join([str(t) for t in texts if t])
    m = OR_RE.search(blob)
    if m:
        return normalize_or(m.group(1))
    return None


def extract_all_or(*texts: str) -> List[str]:
    """Find every distinct orçamento reference across the given text fragments.

    Args:
        *texts: text fragments to search, joined and matched as in `extract_or`.

    Returns:
        List of normalized "OR_YYYY/N" strings, in order of first appearance,
        duplicates removed. Empty list if none found.
    """
    blob = " ".join([str(t) for t in texts if t])
    seen: List[str] = []
    for m in OR_RE.finditer(blob):
        ref = normalize_or(m.group(1))
        if ref not in seen:
            seen.append(ref)
    return seen


def extract_ft(*texts: str) -> Optional[str]:
    """Find the first fatura reference across the given text fragments.

    Args:
        *texts: text fragments to search, joined and matched as in `extract_or`.

    Returns:
        Normalized "FTYYYY/N" string for the first match, or None if no
        fatura reference turns up.
    """
    blob = " ".join([str(t) for t in texts if t])
    m = FT_RE.search(blob)
    if not m:
        return None
    return normalize_ft(m.group(1))


def extract_ref_any(*texts: str, kind: Optional[str] = None) -> Optional[str]:
    """Find the first OR or FT reference across the given text fragments.

    Args:
        *texts: text fragments to search, joined and matched as in `extract_or`.
        kind: optional hint to restrict the search to "OR" or "FT"
            (case-insensitive). If omitted, tries OR first and falls back to
            FT — OR goes first since it's the more common reference type in
            inbound customer email.

    Returns:
        Normalized reference string ("OR_YYYY/N" or "FTYYYY/N"), or None if
        nothing matches.
    """
    kind_norm = (kind or "").upper().strip()
    if kind_norm == "OR":
        return extract_or(*texts)
    if kind_norm == "FT":
        return extract_ft(*texts)

    or_ref = extract_or(*texts)
    if or_ref:
        return or_ref
    return extract_ft(*texts)
