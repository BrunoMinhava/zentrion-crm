"""
================================================================================
MODULE: nef_suppliers_seed
================================================================================
Responsibility:
    A static lookup table mapping each known supplier's canonical name to
    the various alias spellings/abbreviations that show up across their PDF
    purchase orders. Used to normalize supplier names during NEF
    classification so one real-world supplier doesn't end up split across
    several slightly different names.

Data flow:
    app.nef_parser._known_supplier_pairs() flattens this dict into
    (alias, canonical) pairs at import time -> used by
    app.nef_parser._match_known_supplier() and app.nef_sync's supplier
    resolution/consolidation.

Depends on:
    (none — pure data module)

Exposes:
    KNOWN_SUPPLIER_ALIASES

Project: Zentrion CRM — portfolio/demo project
================================================================================

Note: all supplier names/aliases below are fictionalized placeholder data for
this portfolio demo — they don't represent real companies. Please don't
"clean up" or reconcile these against any real-world supplier list.
"""
from typing import Dict, List

# Known suppliers, curated by hand from historical purchase-order documents.
# This is a normalization aid only — the system doesn't depend solely on it.
KNOWN_SUPPLIER_ALIASES: Dict[str, List[str]] = {
    "C.P. Adesivos Ltd": ["C.P. ADESIVOS", "CP ADESIVOS", "ADESIVOS", "C.P.A. ADESIVOS", "C.P.A. ADESIVOS LTD", "CPA ADESIVOS", "CPA ADESIVOS LTD", "C P A ADESIVOS LTD"],
    "Chemlab Ibérica": ["CHEMLAB"],
    "Hydronex": ["HYDRONEX"],
    "Massen Instrumentos": ["MASSEN", "MASSEN GMBH LABORPRODUKTE"],
    "Schunk Componentes": ["SCHUNK"],
    "Auxilab Científica": ["AUXILAB", "AUXILIAR INDUSTRIA Y LABORATORIO"],
    "Fianovis Distribuição": ["FIANOVIS", "S.A.S. FIANOVIS"],
    "Elemental Scientifiq": ["ELEMENTAL SCIENTIFIQ", "ELEMENTAL SCIENTIFIC"],
    "Pro-Optics Technology": ["PRO-OPTICS", "PRO OPTICS", "PRO-OPTICS TECHNOLOGY IBERIA", "PRO-OPTICS TECHNOLOGY IBERIA S.L.", "PRO OPTICS TECHNOLOGY IBERIA"],
    "LabPartner Ibérica": ["LABPARTNER", "LAB PARTNER"],
    "Aquatic Analytics": ["AQUATIC ANALYTICS"],
    "Techflow Labware": ["TECHFLOW"],
    "Eurogrid Supplies": ["EUROGRID"],
    "J.M. Instrumentação": ["J.M INSTRUMENTACAO", "JM INSTRUMENTACAO", "J M INSTRUMENTACAO", "INSTRUMENTA"],
    "Libitex Distribuição": ["LIBITEX"],
    "Courtside Trading": ["COURTSIDE"],
    "Milestone Reagentes": ["MILESTONE"],
    "Esterolab": ["ESTEROLAB"],
    "HPQ Fornecimentos": ["HPQ"],
    "Armex Componentes": ["ARMEX"],
    "Elemental Micro Análise Ltd": ["ELEMENTAL MICRO"],
    "Biovance": ["BIOVANCE", "BIOVANCE CIENTIFICA"],
    "Isochem Labware": ["ISOCHEM"],
    "First Science Supplies": ["FIRST SCIENCE"],
    "Laborvitae": ["LABORVITAE"],
    "IDN Científica": ["IDN"],
    "Ossilab": ["OSSILAB"],
    "Águas do Vale": ["AGUAS DO VALE", "ÁGUAS DO VALE"],
    "Labtrek": ["LABTREK"],
    "Labinorte": ["LABINORTE"],
    "Gabtech Systems": ["GABTECH"],
    "Arkalab": ["ARKALAB"],
    "Vicent Distribuição": ["VICENT"],
    "Dimlab": ["DIMLAB"],
}
