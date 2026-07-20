"""
================================================================================
MODULE: CRM Router
================================================================================
Responsibility:
    CRM analytics/alerts routes: /api/crm/*. Moved verbatim from
    app/main.py. `api_crm_alerts` keeps the manual `SessionLocal()`/
    try-finally pattern instead of switching to `Depends(get_db)`, because
    `api_crm_notifications` calls it directly as a plain Python function
    below - a Depends-injected parameter can't be satisfied by a direct
    call like that, so converting it would either break that call or leak
    an unmanaged session. Same pattern shows up in nefs.py's status/estado
    pair, for the same reason.

Data flow:
    Frontend (dashboard/app.js) -> FastAPI router -> app.services.orcamento_service
    / app.orcamento_enhancements -> SQLAlchemy ORM -> SQLite

Depends on:
    - app.database (SessionLocal, get_db)
    - app.models (Orcamento)
    - app.orcamento_enhancements (suggest_followup, utc_now)
    - app.services.orcamento_service (_to_iso, _email_is_ours)

Exposes:
    GET /api/crm/kpis, GET /api/crm/alerts, GET /api/crm/notifications,
    GET /api/crm/summary_daily

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models import Orcamento
from app.orcamento_enhancements import suggest_followup, utc_now
from app.services.orcamento_service import _to_iso, _email_is_ours

router = APIRouter()


@router.get("/api/crm/kpis")
def api_crm_kpis(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Compute month-to-date CRM KPIs for the dashboard's overview cards.

    Called on dashboard load / KPI panel refresh.

    Args:
        db: Injected DB session.

    Returns:
        `{"ok": True, "total_mes": int, "concluidos_mes": int,
        "nao_comprados_mes": int, "conversao_mes": float, "novos": int,
        "por_rever": int, "prioridade_alta": int, "media_dias_conclusao":
        float, "top_clientes": [{"email": str, "total": int}, ...]}`.
        Everything's scoped to the current calendar month except
        `novos`/`por_rever`/`prioridade_alta`/`top_clientes`, which are
        all-time.
    """
    now = utc_now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    total_mes = db.query(func.count(Orcamento.id)).filter(Orcamento.data_envio >= month_start).scalar() or 0
    concluidos_mes = (
        db.query(func.count(Orcamento.id))
        .filter(Orcamento.data_envio >= month_start, Orcamento.estado == "Concluído")
        .scalar()
        or 0
    )
    nao_mes = (
        db.query(func.count(Orcamento.id))
        .filter(Orcamento.data_envio >= month_start, Orcamento.estado == "Não comprado")
        .scalar()
        or 0
    )
    novos = db.query(func.count(Orcamento.id)).filter(Orcamento.is_new == 1).scalar() or 0
    por_rever = db.query(func.count(Orcamento.id)).filter(Orcamento.seen == 0).scalar() or 0
    prioridade_alta = db.query(func.count(Orcamento.id)).filter(Orcamento.prioridade == "Alta").scalar() or 0

    conversao = round((int(concluidos_mes) / int(total_mes)) * 100, 1) if total_mes else 0.0

    top_clients = (
        db.query(Orcamento.email, func.count(Orcamento.id).label("total"))
        .filter(func.trim(func.coalesce(Orcamento.email, "")) != "")
        .group_by(Orcamento.email)
        .order_by(func.count(Orcamento.id).desc())
        .limit(5)
        .all()
    )

    dias_conclusao = []
    concl_rows = (
        db.query(Orcamento)
        .filter(Orcamento.estado == "Concluído", Orcamento.data_envio.isnot(None), Orcamento.updated_at.isnot(None))
        .all()
    )
    for row in concl_rows:
        try:
            days = (row.updated_at - row.data_envio).days
        except Exception:
            days = 0
        dias_conclusao.append(max(0, int(days)))
    media_dias_conclusao = round(sum(dias_conclusao) / len(dias_conclusao), 1) if dias_conclusao else 0.0

    return {
        "ok": True,
        "total_mes": int(total_mes),
        "concluidos_mes": int(concluidos_mes),
        "nao_comprados_mes": int(nao_mes),
        "conversao_mes": conversao,
        "novos": int(novos),
        "por_rever": int(por_rever),
        "prioridade_alta": int(prioridade_alta),
        "media_dias_conclusao": media_dias_conclusao,
        "top_clientes": [{"email": email or "", "total": int(total or 0)} for email, total in top_clients],
    }


@router.get("/api/crm/alerts")
def api_crm_alerts(limit: int = 100) -> Dict[str, Any]:
    """Build a list of business alerts (new/stale/high-priority/unread orçamentos, etc).

    Called directly by the dashboard's alerts panel, and internally by
    `api_crm_notifications` below (a plain Python call, not an HTTP
    round-trip) to source the notification bell's items. Scans the most
    recent orçamentos and derives multiple alert types per row - a single
    row can produce several alerts - based on business rules: unreviewed
    new rows, no-reply staleness, missing follow-up, flagged notes, high
    priority, and unread customer replies.

    Args:
        limit: Max number of *source rows* to scan (clamped to [20, 300]
            internally) - this is NOT the max number of alerts returned,
            since one row can yield several. The final alerts list gets
            separately truncated to `limit` (or 100 if `limit <= 0`).

    Returns:
        `{"ok": True, "total": int, "alerts": [dict, ...]}`. Each alert
        dict has: type, severity ("high"/"warning"/"info"), or_ref, title,
        detail, estado, prioridade, cliente, email, days_no_reply,
        last_activity, seen, suggestion.
    """
    db = SessionLocal()
    try:
        rows = (
            db.query(Orcamento)
            .order_by(Orcamento.data_envio.desc().nullslast(), Orcamento.id.desc())
            .limit(max(20, min(int(limit or 100), 300)))
            .all()
        )
        alerts = []
        for row in rows:
            ref = row.referencia or ""
            estado = row.estado or "Ativo"
            days = int(row.days_no_reply or 0)
            notas = (row.notas or "").strip()

            if int(row.is_new or 0) == 1:
                alerts.append(
                    {
                        "type": "novo_por_rever",
                        "severity": "warning",
                        "or_ref": ref,
                        "title": "Novo orçamento por rever",
                        "detail": "Entrou via sync e ainda não foi validado.",
                        "estado": estado,
                        "prioridade": row.prioridade or "Média",
                        "cliente": row.cliente or "",
                        "email": row.email or "",
                        "days_no_reply": days,
                        "last_activity": _to_iso(row.last_activity),
                        "seen": int(row.seen or 0),
                        "suggestion": suggest_followup(row),
                    }
                )
            if estado not in {"Concluído", "Não comprado"} and days >= 3:
                alerts.append(
                    {
                        "type": "sem_resposta",
                        "severity": "warning",
                        "or_ref": ref,
                        "title": "Sem resposta",
                        "detail": f"Sem resposta há {days} dias.",
                        "estado": estado,
                        "prioridade": row.prioridade or "Média",
                        "cliente": row.cliente or "",
                        "email": row.email or "",
                        "days_no_reply": days,
                        "last_activity": _to_iso(row.last_activity),
                        "seen": int(row.seen or 0),
                        "suggestion": suggest_followup(row),
                    }
                )
            if estado not in {"Concluído", "Não comprado"} and int(row.follow_up or 0) == 0 and days >= 5:
                alerts.append(
                    {
                        "type": "sem_followup",
                        "severity": "info",
                        "or_ref": ref,
                        "title": "Sem follow-up marcado",
                        "detail": "Existe risco de atraso comercial.",
                        "estado": estado,
                        "prioridade": row.prioridade or "Média",
                        "cliente": row.cliente or "",
                        "email": row.email or "",
                        "days_no_reply": days,
                        "last_activity": _to_iso(row.last_activity),
                        "seen": int(row.seen or 0),
                        "suggestion": suggest_followup(row),
                    }
                )
            if notas and ("!" in notas or "urgente" in notas.lower() or "importante" in notas.lower()):
                alerts.append(
                    {
                        "type": "nota_importante",
                        "severity": "high",
                        "or_ref": ref,
                        "title": "Nota importante",
                        "detail": notas[:140],
                        "estado": estado,
                        "prioridade": row.prioridade or "Média",
                        "cliente": row.cliente or "",
                        "email": row.email or "",
                        "days_no_reply": days,
                        "last_activity": _to_iso(row.last_activity),
                        "seen": int(row.seen or 0),
                        "suggestion": suggest_followup(row),
                    }
                )
            if (row.prioridade or "Média") == "Alta":
                alerts.append(
                    {
                        "type": "prioridade_alta",
                        "severity": "high",
                        "or_ref": ref,
                        "title": "Prioridade alta",
                        "detail": "Orçamento classificado com prioridade alta.",
                        "estado": estado,
                        "prioridade": row.prioridade or "Média",
                        "cliente": row.cliente or "",
                        "email": row.email or "",
                        "days_no_reply": days,
                        "last_activity": _to_iso(row.last_activity),
                        "seen": int(row.seen or 0),
                        "suggestion": suggest_followup(row),
                    }
                )
            if int(row.seen or 0) == 0 and (row.last_from or "").strip() and not _email_is_ours(row.last_from or ""):
                alerts.append(
                    {
                        "type": "resposta_nao_revista",
                        "severity": "warning",
                        "or_ref": ref,
                        "title": "Resposta recebida por rever",
                        "detail": "Existe resposta recente do cliente ainda não revista.",
                        "estado": estado,
                        "prioridade": row.prioridade or "Média",
                        "cliente": row.cliente or "",
                        "email": row.email or "",
                        "days_no_reply": days,
                        "last_activity": _to_iso(row.last_activity),
                        "seen": int(row.seen or 0),
                        "suggestion": suggest_followup(row),
                    }
                )

        return {"ok": True, "total": len(alerts), "alerts": alerts[: limit if limit > 0 else 100]}
    finally:
        db.close()


@router.get("/api/crm/notifications")
def api_crm_notifications(limit: int = 15) -> Dict[str, Any]:
    """Return the top N alerts sorted by severity, for the notification bell.

    Called on dashboard load and periodic polling to populate the
    notification bell/dropdown. Sources its data from `api_crm_alerts`
    (called directly as a plain function), oversampling by 2x so we're
    sorting by severity across a wider pool before truncating to `limit`.

    Args:
        limit: Desired number of notifications (clamped to [5, 50]).

    Returns:
        `{"ok": True, "notifications": [dict, ...]}`, same alert dict
        shape as `api_crm_alerts`, sorted high -> warning -> info.
    """
    alerts_payload = api_crm_alerts(limit=max(40, int(limit or 15) * 2))
    alerts = (alerts_payload or {}).get("alerts", [])
    notifications = sorted(
        alerts,
        key=lambda item: {"high": 0, "warning": 1, "info": 2}.get(item.get("severity"), 3),
    )[: max(5, min(int(limit or 15), 50))]
    return {"ok": True, "notifications": notifications}


@router.get("/api/crm/summary_daily")
def api_crm_summary_daily(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Compute today's CRM summary counters for the dashboard's daily digest.

    Called on dashboard load / daily-summary panel refresh.

    Args:
        db: Injected DB session.

    Returns:
        `{"ok": True, "novos_hoje": int, "followups_pendentes": int,
        "prioridades_altas": int, "por_rever": int, "concluidos_recentes":
        int}`. `novos_hoje` and `concluidos_recentes` are scoped to today
        (since midnight); the rest are all-time.
    """
    now = utc_now()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    novos_hoje = db.query(func.count(Orcamento.id)).filter(Orcamento.data_envio >= day_start).scalar() or 0
    followups = (
        db.query(func.count(Orcamento.id))
        .filter(Orcamento.follow_up == 1, Orcamento.estado.notin_(["Concluído", "Não comprado"]))
        .scalar()
        or 0
    )
    prioridades_altas = db.query(func.count(Orcamento.id)).filter(Orcamento.prioridade == "Alta").scalar() or 0
    por_rever = db.query(func.count(Orcamento.id)).filter(Orcamento.seen == 0).scalar() or 0
    concluidos_recentes = (
        db.query(func.count(Orcamento.id))
        .filter(Orcamento.estado == "Concluído", Orcamento.updated_at >= day_start)
        .scalar()
        or 0
    )
    return {
        "ok": True,
        "novos_hoje": int(novos_hoje),
        "followups_pendentes": int(followups),
        "prioridades_altas": int(prioridades_altas),
        "por_rever": int(por_rever),
        "concluidos_recentes": int(concluidos_recentes),
    }
