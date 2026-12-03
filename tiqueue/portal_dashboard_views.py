"""Dashboards do Helpdesk: a aba "Dashboards" da barra superior do portal.

Quem atende e tem o Painel do Helpdesk liberado vê o painel completo (o mesmo
do Dashes, com filtro cruzado) aqui dentro, sem trocar de área nem pedir o
login do Dashes. Os demais veem o resumo abaixo: o atendente, de todos os
chamados; o solicitante, só dos dele. O resumo é calculado aqui e chega pronto
ao template; o JavaScript da tela só desenha (maxisysCharts.js).
"""

import logging


from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from . import helpdesk_bi
from .helpdesk_bi import (
    CHANNEL_COLORS,
    PRIORITY_COLORS,
    PRIORITY_LABELS,
    STATUS_COLORS,
    month_key,
    month_label,
)
from .models import PortalDemand
from .views import _portal_can_attend, _portal_can_view_helpdesk_panel, _portal_topbar_context

logger = logging.getLogger(__name__)

PERIODS = [
    ("30", "30 dias", 30),
    ("90", "90 dias", 90),
    ("180", "6 meses", 180),
    ("365", "12 meses", 365),
]
DEFAULT_PERIOD = "90"
TOP_LIMIT = 8


def _period(request):
    chosen = request.GET.get("periodo") or DEFAULT_PERIOD
    for key, label, days in PERIODS:
        if key == chosen:
            return key, label, days
    return next(entry for entry in PERIODS if entry[0] == DEFAULT_PERIOD)


def _buckets(start, today, days):
    """Semanas até 90 dias; meses acima disso. Devolve (chave_de, rótulos)."""
    if days <= 90:
        monday = start - timedelta(days=start.weekday())
        weeks = []
        cursor = monday
        while cursor <= today:
            weeks.append(cursor)
            cursor += timedelta(days=7)

        def key_of(moment):
            day = timezone.localtime(moment).date()
            return (day - monday).days // 7

        return key_of, [week.strftime("%d/%m") for week in weeks]

    first, last = month_key(start), month_key(today)

    def key_of(moment):
        return month_key(timezone.localtime(moment).date()) - first

    return key_of, [month_label(key) for key in range(first, last + 1)]


def _hours(start, end):
    if not start or not end or end < start:
        return None
    return (end - start).total_seconds() / 3600


def duration_label(hours):
    """Até 48 h em horas; acima disso em dias, que é como se lê prazo de chamado."""
    if hours is None:
        return "–"
    if hours < 48:
        return f"{hours:.1f} h".replace(".", ",")
    return f"{hours / 24:.1f} dias".replace(".", ",")


def _ranked(counter, labels, colors=None, limit=None):
    """Lista de barras horizontais: maior primeiro, com percentual do maior."""
    items = counter.most_common(limit)
    top = items[0][1] if items else 0
    return [
        {
            "label": labels.get(key, key) if isinstance(labels, dict) else labels(key),
            "value": value,
            "pct": round(value * 100 / top) if top else 0,
            "color": (colors or {}).get(key, "--mx-chart-1"),
        }
        for key, value in items
    ]


def build_dashboard(user, days, today=None):
    today = today or timezone.localdate()
    start = today - timedelta(days=days - 1)
    start_at = timezone.make_aware(datetime.combine(start, time.min))
    staff = _portal_can_attend(user)

    base = PortalDemand.objects.all() if staff else PortalDemand.objects.filter(requester=user)
    opened = list(
        base.filter(created_at__gte=start_at).values(
            "status", "priority_level", "opened_via", "created_at", "first_response_at",
            "task_group__name", "feedback_rating",
        )
    )
    closed = list(
        base.filter(status=PortalDemand.STATUS_COMPLETED, completed_at__gte=start_at).values(
            "created_at", "completed_at", "resolution_due_at", "assigned_to__nameUser", "assigned_to__username",
            "feedback_rating",
        )
    )
    open_now = base.filter(status__in=PortalDemand.OPEN_STATUSES)
    open_now_count = open_now.count()
    overdue_now = open_now.filter(resolution_due_at__lt=timezone.now()).exclude(
        status=PortalDemand.STATUS_WAITING
    ).count()

    # Abertos x concluídos no tempo, e tempo médio de resolução por período.
    key_of, labels = _buckets(start, today, days)
    opened_series = [0] * len(labels)
    closed_series = [0] * len(labels)
    resolution_sum = defaultdict(float)
    resolution_n = defaultdict(int)
    for row in opened:
        index = key_of(row["created_at"])
        if 0 <= index < len(labels):
            opened_series[index] += 1
    for row in closed:
        index = key_of(row["completed_at"])
        if 0 <= index < len(labels):
            closed_series[index] += 1
            hours = _hours(row["created_at"], row["completed_at"])
            if hours is not None:
                resolution_sum[index] += hours
                resolution_n[index] += 1
    resolution_series = [
        round(resolution_sum[i] / resolution_n[i], 1) if resolution_n[i] else None for i in range(len(labels))
    ]

    resolution_hours = [h for h in (_hours(r["created_at"], r["completed_at"]) for r in closed) if h is not None]
    first_response_hours = [
        h for h in (_hours(r["created_at"], r["first_response_at"]) for r in opened) if h is not None
    ]
    with_sla = [r for r in closed if r["resolution_due_at"]]
    sla_met = sum(1 for r in with_sla if r["completed_at"] <= r["resolution_due_at"])
    ratings = [r["feedback_rating"] for r in closed if r["feedback_rating"]]

    def avg(values):
        return round(sum(values) / len(values), 1) if values else None

    status_labels = dict(PortalDemand.STATUS_CHOICES)
    channel_labels = dict(PortalDemand.OPENED_VIA_CHOICES)
    dashboard = {
        "is_staff_view": staff,
        "kpis": {
            "open_now": open_now_count,
            "overdue_now": overdue_now,
            "opened": len(opened),
            "closed": len(closed),
            "resolution_avg_h": avg(resolution_hours),
            "first_response_avg_h": avg(first_response_hours),
            "resolution_avg_label": duration_label(avg(resolution_hours)),
            "first_response_avg_label": duration_label(avg(first_response_hours)),
            "sla_pct": round(sla_met * 100 / len(with_sla)) if with_sla else None,
            "sla_total": len(with_sla),
            "rating_avg": avg(ratings),
            "rating_n": len(ratings),
        },
        "timeline": {
            "labels": labels,
            "opened": opened_series,
            "closed": closed_series,
            "resolution": resolution_series,
            "grain": "semana" if days <= 90 else "mês",
        },
        "by_status": _ranked(
            Counter(r["status"] for r in opened), status_labels, STATUS_COLORS
        ),
        "by_priority": _ranked(
            Counter(r["priority_level"] or "medium" for r in opened),
            lambda key: PRIORITY_LABELS.get(key, key),
            PRIORITY_COLORS,
        ),
        "by_area": _ranked(
            Counter(r["task_group__name"] or "Sem área" for r in opened), {}, None, TOP_LIMIT
        ),
        "by_channel": _ranked(
            Counter(r["opened_via"] for r in opened), channel_labels, CHANNEL_COLORS
        ),
        "by_attendant": [],
    }
    if staff:
        dashboard["by_attendant"] = _ranked(
            Counter(
                (r["assigned_to__nameUser"] or r["assigned_to__username"] or "Sem atendente").strip()
                for r in closed
            ),
            {},
            None,
            TOP_LIMIT,
        )
    return dashboard


def _helpdesk_panel(request):
    """O Painel do Helpdesk dentro do Helpdesk. `?formato=json` atende o "Ao vivo"."""
    wants_json = request.GET.get("formato") == "json"
    context = {
        **_portal_topbar_context(request.user, "dashboards", "Dashboards"),
        "panel_heading": "Painel do Helpdesk",
        "data_error": None,
        "queue_url": reverse("portalPendingDemandsPage"),
        "can_access_internal": True,
    }
    try:
        payload = helpdesk_bi.helpdesk_payload()
    except Exception as exc:  # banco fora do ar: a tela explica em vez de quebrar
        logger.exception("Falha ao montar o Painel do Helpdesk")
        message = f"Não foi possível ler a base de chamados: {exc}"
        if wants_json:
            return JsonResponse({"error": message}, status=502)
        context["data_error"] = message
        return render(request, "tiqueue/portal_helpdesk_panel.html", context)

    # Os detalhes dos chamados da tabela vêm daqui, e não do Dashes (que pede o login de lá).
    payload["details_url"] = reverse("portalDashboardsTickets")
    if wants_json:
        return JsonResponse(payload)
    context["payload"] = payload
    return render(request, "tiqueue/portal_helpdesk_panel.html", context)


@login_required
def portalDashboardsTickets(request):
    """Protocolo e assunto dos chamados listados na tabela do painel (`?ids=1,2`)."""
    if not _portal_can_view_helpdesk_panel(request.user):
        return JsonResponse({"error": "Sem acesso ao Painel do Helpdesk."}, status=403)
    ids = (request.GET.get("ids") or "").split(",")
    return JsonResponse({"tickets": helpdesk_bi.ticket_details(ids)})


@login_required
def portalDashboardsPage(request):
    if _portal_can_view_helpdesk_panel(request.user):
        return _helpdesk_panel(request)
    period_key, period_label, days = _period(request)
    dashboard = build_dashboard(request.user, days)
    return render(
        request,
        "tiqueue/portal_dashboards.html",
        {
            "dashboard": dashboard,
            "periods": PERIODS,
            "period_key": period_key,
            "period_label": period_label,
            **_portal_topbar_context(request.user, "dashboards", "Dashboards"),
        },
    )
