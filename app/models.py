"""
================================================================================
MODULE: models
================================================================================
Responsibility:
    The SQLAlchemy ORM models for every table in the CRM's SQLite database —
    email log, orçamentos (quotes), OR/FT links, NEF (supplier purchase
    order) documents/items/invoices, calendar, push subscriptions, and
    orçamento history/tasks.

Data flow:
    app.database.Base -> app.models (table/column declarations) -> read by
    app.bootstrap (schema migration), app.database (create_all at startup),
    and every app.services / app.routers module that queries these tables.

Depends on:
    - app.database (Base)

Exposes:
    EmailLog, Orcamento, OrFtLink, FaturaPendente, NefSupplier, NefDocument,
    NefItem, NefInvoice, NefCustomerNote, NefDestinatario, CalendarEvent,
    PushSubscription, OrcamentoHistory, OrcamentoTask

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from sqlalchemy import Column, Integer, Float, String, DateTime, Text, UniqueConstraint, ForeignKey
from sqlalchemy.sql import func
from app.database import Base


class EmailLog(Base):
    """A single fetched email (inbound or outbound), with parsed OR/FT reference tags."""
    __tablename__ = "email_logs"

    id = Column(Integer, primary_key=True, index=True)
    mailbox = Column(String, default="INBOX")

    message_id = Column(String, index=True, nullable=True)
    in_reply_to = Column(String, nullable=True)

    date = Column(DateTime(timezone=True), nullable=True)

    from_addr = Column(String, nullable=True)
    to_addr = Column(Text, nullable=True)
    cc_addr = Column(Text, nullable=True)

    subject = Column(Text, nullable=True)
    body = Column(Text, nullable=True)

    attachments = Column(Text, nullable=True)

    reference = Column(String, index=True, nullable=True)
    or_ref = Column(String, index=True, nullable=True)
    ft_ref = Column(String, index=True, nullable=True)
    doc_type = Column(String, default="other")
    direction = Column(String, default="unknown")

    __table_args__ = (
        UniqueConstraint("message_id", name="uq_message_id"),
    )


class Orcamento(Base):
    """A customer quote (orçamento), tracked from the moment it's sent to close.

    `estado`/`follow_up`/`days_no_reply` come from app.logic.compute_state()
    reading the linked email thread. The `*_manual` integer flags (0/1) are
    a lock pattern: once a user hand-edits a field in the UI, the matching
    `<field>_manual` flag gets set so the next automatic sync won't quietly
    stomp on their edit (see app.orcamento_enhancements for the shared
    helpers around this pattern).
    """
    __tablename__ = "orcamentos"

    id = Column(Integer, primary_key=True, index=True)
    referencia = Column(String, unique=True, index=True)

    cliente = Column(String, nullable=True)
    email = Column(String, nullable=True)

    data_envio = Column(DateTime(timezone=True), nullable=True)
    estado = Column(String, default="Ativo")
    ft_associada = Column(String, nullable=True)
    notas = Column(Text, nullable=True)
    is_new = Column(Integer, default=0)
    seen = Column(Integer, default=1)

    last_activity = Column(DateTime(timezone=True), nullable=True)
    last_from = Column(String, nullable=True)

    days_no_reply = Column(Integer, default=0)
    follow_up = Column(Integer, default=0)
    prioridade = Column(String, default="Média")
    tags = Column(Text, nullable=True)
    motivo_perdido = Column(Text, nullable=True)
    score = Column(String, default="")
    hot_cliente = Column(Integer, default=0)
    pdf_filename = Column(String, nullable=True)
    valor = Column(Float, nullable=True)
    last_manual_save = Column(DateTime(timezone=True), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    # Campos manuais protegidos contra overwrite no sync automático.
    cliente_manual = Column(Integer, default=0)
    email_manual = Column(Integer, default=0)
    estado_manual = Column(Integer, default=0)
    ft_associada_manual = Column(Integer, default=0)
    notas_manual = Column(Integer, default=0)
    prioridade_manual = Column(Integer, default=0)
    tags_manual = Column(Integer, default=0)
    motivo_perdido_manual = Column(Integer, default=0)
    valor_manual = Column(Integer, default=0)

    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class OrFtLink(Base):
    """A manual or automatic link between an OR (quote) reference and its resulting FT (invoice) reference."""
    __tablename__ = "or_ft_links"

    id = Column(Integer, primary_key=True, index=True)
    or_ref = Column(String, unique=True, index=True)
    ft_ref = Column(String, unique=True, index=True)
    mode = Column(String, default="manual")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class FaturaPendente(Base):
    """An invoice (FT) reference seen in email that hasn't yet been matched/linked to an Orcamento."""
    __tablename__ = "faturas_pendentes"

    id = Column(Integer, primary_key=True, index=True)
    ft_ref = Column(String, unique=True, index=True)
    date = Column(DateTime(timezone=True), nullable=True)
    from_addr = Column(String, nullable=True)
    to_addr = Column(Text, nullable=True)
    subject = Column(Text, nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class NefSupplier(Base):
    """A supplier vendor, normalized/deduplicated by app.nef_sync from parsed purchase-order PDFs."""
    __tablename__ = "nef_suppliers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)

    nif = Column(String, nullable=True)
    contacto = Column(String, nullable=True)
    telefone = Column(String, nullable=True)
    email = Column(String, nullable=True)
    morada = Column(Text, nullable=True)
    notas = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class NefDocument(Base):
    """A supplier purchase-order document ("NEF"), imported from a sent-mailbox PDF attachment.

    `our_nef_ref` is our own internal "NEF YYYY/N" numbering (see
    app.nef_sync._next_nef_ref) — different from `document_number`, which
    is whatever reference the supplier's own document happens to use.
    """
    __tablename__ = "nef_documents"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, ForeignKey("nef_suppliers.id"), index=True, nullable=False)

    original_filename = Column(String, nullable=False)
    saved_filename = Column(String, nullable=False)

    our_nef_ref = Column(String, index=True, nullable=True)
    document_number = Column(String, index=True, nullable=True)
    document_date = Column(String, nullable=True)
    customer_order_ref = Column(String, nullable=True)
    total_amount = Column(String, nullable=True)
    para_clientes = Column(Text, nullable=True)
    moradas_entrega = Column(Text, nullable=True)  # JSON: [{nome, morada}]

    estado = Column(String, default="Pendente", nullable=False)

    raw_text = Column(Text, nullable=True)
    source_message_id = Column(String, index=True, nullable=True)
    attachment_hash = Column(String, index=True, nullable=True)
    email_from = Column(Text, nullable=True)
    email_subject = Column(Text, nullable=True)
    email_date = Column(String, nullable=True)
    import_source = Column(String, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class NefItem(Base):
    """A single line item parsed out of a NefDocument's PDF text (ref, description, qty, price)."""
    __tablename__ = "nef_items"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("nef_documents.id"), index=True, nullable=False)

    ref = Column(String, nullable=True)
    descricao = Column(Text, nullable=True)
    quantidade = Column(String, nullable=True)
    preco = Column(String, nullable=True)
    valor = Column(String, nullable=True)
    localizacao = Column(String, nullable=True)
    nossa_ref = Column(String, nullable=True)


class NefInvoice(Base):
    """A supplier invoice reference/note manually attached to a NefDocument after the fact."""
    __tablename__ = "nef_invoices"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("nef_documents.id"), index=True, nullable=False)

    invoice_ref = Column(String, nullable=False, index=True)
    invoice_note = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class NefCustomerNote(Base):
    """A user-uploaded supporting file (note/attachment) attached to a NefDocument."""
    __tablename__ = "nef_customer_notes"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("nef_documents.id"), index=True, nullable=False)

    original_filename = Column(String, nullable=False)
    saved_filename = Column(String, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class NefDestinatario(Base):
    """Known client delivery addresses — used for autocomplete in NEF form."""
    __tablename__ = "nef_destinatarios"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False, index=True)
    morada = Column(Text, nullable=True)
    notas = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CalendarEvent(Base):
    """A user-created reminder/event, optionally recurring (see `recurrence`/`repeat_value`/`repeat_unit`)."""
    __tablename__ = "calendar_events"

    id = Column(Integer, primary_key=True, index=True)
    owner = Column(String, nullable=False, default="geral", index=True)
    title = Column(String, nullable=False)
    notes = Column(Text, nullable=True)
    event_date = Column(String, nullable=True)
    event_time = Column(String, nullable=True)
    recurrence = Column(String, nullable=False, default="once")  # 'once' or 'repeat'
    repeat_value = Column(Integer, nullable=True, default=1)     # e.g. 10
    repeat_unit = Column(String, nullable=True, default="days")  # seconds/minutes/hours/days/weeks/months/years
    next_due = Column(String, nullable=True, index=True)
    active = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PushSubscription(Base):
    """A registered Web Push subscription (browser endpoint + encryption keys) for notification delivery."""
    __tablename__ = "push_subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    endpoint = Column(Text, nullable=False, unique=True)
    p256dh = Column(Text, nullable=False)
    auth = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class OrcamentoHistory(Base):
    """An audit-log entry for a single Orcamento — one row per field change or notable event."""
    __tablename__ = "orcamento_history"

    id = Column(Integer, primary_key=True, index=True)
    or_ref = Column(String, index=True, nullable=False)
    event_type = Column(String, index=True, nullable=False)
    title = Column(String, nullable=False)
    details = Column(Text, nullable=True)
    field_name = Column(String, nullable=True)
    old_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    source = Column(String, default="system", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class OrcamentoTask(Base):
    """A user-created to-do item linked to an Orcamento (e.g. "follow up by Friday")."""
    __tablename__ = "orcamento_tasks"

    id = Column(Integer, primary_key=True, index=True)
    or_ref = Column(String, index=True, nullable=False)
    title = Column(String, nullable=False)
    notes = Column(Text, nullable=True)
    prioridade = Column(String, default="Média", nullable=False)
    due_date = Column(DateTime(timezone=True), nullable=True)
    done = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
