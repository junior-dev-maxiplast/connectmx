"""Comitê Comercial do Dashes (regras em `tiqueue/committee.py`): painel dos 9 indicadores, "Expandir dados",
justificativas, ações e decisões, top 100 clientes e as metas digitadas. Tudo grava no banco do ConnectMX."""

import json
from datetime import date

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import budget_panel, committee, sales_budget
from .models import CommitteeAction, CommitteeMonthClose, CommitteeNote, CommitteeValue
from .views import _dashes_access_required, _maxisys_shell

SLUG = "commercial-committee"
TITLE = "Comitê Comercial"
MAX_TEXT = 4000


def _int(value):
    text = str(value if value is not None else "").strip()
    return int(text) if text.lstrip("-").isdigit() else None


def _profile_url_template():
    return reverse("dashesCustomerProfilePage", args=[0]).replace("/0/", "/__code__/")


def _profile_url(code):
    return _profile_url_template().replace("__code__", str(code))


def _year_month(request, today):
    years = committee.available_years(today)
    year = _int(request.GET.get("ano"))
    if year not in years:
        year = today.year
    month = _int(request.GET.get("mes"))
    if month is None or not 1 <= month <= 12:
        month = committee.default_month(year, today)
    if year == today.year and month > today.month:
        month = today.month
    return years, year, month


def _branch(request):
    """Filial do filtro (?filial=<unidade do orçamento>), ou None para a empresa toda."""
    return committee.parse_branch(request.GET.get("filial"))


def _branch_query(branch):
    return f"&filial={branch}" if branch else ""


# Telas com o filtro de filial. Ações e decisões, Metas e dados e a Ata são da empresa toda.
BRANCH_PAGES = ("panel", "top")


def _branch_chips(page_url, year, month, branch):
    """Filtro de filial: "Todas" (a empresa) e uma por unidade do orçamento, cada uma com a sua cor (committee.css)."""
    base = f"{page_url}?ano={year}&mes={month}"
    chips = [{"code": "", "label": "Todas", "url": base, "active": branch is None}]
    chips += [{"code": code, "label": name, "url": f"{base}&filial={code}", "active": branch == code} for code, name in committee.BRANCHES]
    return chips


def _nav(active, year=None, month=None, branch=None):
    query = f"?ano={year}" + (f"&mes={month}" if month else "") if year else ""
    items = [
        ("panel", "Painel", "dashesCommitteePanel", "chart"),
        ("actions", "Ações e decisões", "dashesCommitteeActions", "target"),
        ("top", "Top 100 clientes", "dashesCommitteeTopCustomers", "star"),
        ("goals", "Metas e dados", "dashesCommitteeGoals", "layers"),
        ("minutes", "Ata do comitê", "dashesCommitteeMinutes", "history"),
    ]
    extra = _branch_query(branch) if year else ""
    return [{"key": key, "label": label, "url": reverse(name) + (query if key != "actions" else "") + (extra if key in BRANCH_PAGES else ""),
             "icon": icon, "active": key == active}
            for key, label, name, icon in items]


def _month_chips(page_url, year, month, today, closed=(), branch=None):
    chips = []
    for number, label in enumerate(committee.MONTHS_SHORT, start=1):
        available = year < today.year or (year == today.year and number <= today.month)
        chips.append({"number": number, "label": label, "url": f"{page_url}?ano={year}&mes={number}{_branch_query(branch)}", "active": number == month,
                      "available": available, "running": year == today.year and number == today.month, "closed": number in closed})
    return chips


def _json(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _who(user):
    return (user.get_full_name() or user.username) if user and user.is_authenticated else ""


def _can_edit(user):
    """Pode gravar as metas e os dados digitados do comitê: opção "Editar metas e dados do comitê" do cadastro
    do usuário, ou administrador. Justificativas, ações e a ata não dependem disto."""
    return bool(user and user.is_authenticated and getattr(user, "can_edit_committee_data", False))


NO_EDIT = ("Sem permissão para alterar as metas e os dados do comitê. Peça a um administrador para marcar "
           "\"Editar metas e dados do comitê\" no seu cadastro de usuário.")
NO_CLOSE = ("Sem permissão para fechar o mês. Fecha o mês quem tem \"Editar metas e dados do comitê\" no cadastro "
            "de usuário (ou é administrador).")


def _close_config(request, data, today):
    """O que as telas precisam para o botão "Fechar o mês": se pode fechar (e por que não), o que falta e o resumo."""
    check = committee.close_check(data, today)
    counts = {status: sum(1 for row in data["rows"] if row["status"] == status) for status in committee.STATUS_LABELS}
    return {
        "url": reverse("dashesCommitteeMonthClose"), "year": data["year"], "month": data["month"], "label": data["month_label"],
        "closed": data.get("closed"), "allowed": _can_edit(request.user), "data_at": data.get("loaded_at", ""),
        "counts": counts, **check,
    }


# ---------------------------------------------------------------------------
# Painel
# ---------------------------------------------------------------------------

@_dashes_access_required(SLUG)
def dashesCommitteePanel(request):
    today = date.today()
    years, year, month = _year_month(request, today)
    branch = _branch(request)
    page_url = reverse("dashesCommitteePanel")
    context = {
        **_maxisys_shell(request, SLUG, TITLE),
        "committee_page": "panel", "nav": _nav("panel", year, month, branch), "years": years, "year": year, "month": month,
        "month_chips": _month_chips(page_url, year, month, today, branch=branch), "page_url": page_url,
        "branch": committee.branch_json(branch), "branch_chips": _branch_chips(page_url, year, month, branch), "branch_query": _branch_query(branch),
        "actions_url": reverse("dashesCommitteeActions"), "goals_url": reverse("dashesCommitteeGoals"),
        "data_error": None, "current": None,
    }
    try:
        data = committee.panel_data(year, month, today, branch)
        current = committee.current_month_summary(today, branch) if year == today.year else None
        # O fechamento do mês e o roteiro são do total da empresa, mesmo na visão de uma filial.
        company = data if branch is None else committee.panel_data(year, month, today)
        company_current = current if branch is None else (committee.current_month_summary(today) if year == today.year else None)
    except Exception as exc:
        message = f"Não foi possível consultar o ERP Senior: {exc}"
        if request.GET.get("formato") == "json":
            return JsonResponse({"error": message}, status=502)
        context["data_error"] = message
        return render(request, "tiqueue/maxisys/committee_panel.html", context)
    if request.GET.get("formato") == "json":
        return JsonResponse({**data, "current": current})
    goals_url = f"{reverse('dashesCommitteeGoals')}?ano={year}"
    close = _close_config(request, company, today)
    context.update({
        "month_chips": _month_chips(page_url, year, month, today, data["closed_months"], branch), "close": close,
        "data": data, "current": current, "rows": data["rows"], "counters": data["counters"],
        "panel_payload": {**data, "current": current}, "tolerance_label": f"{data['tolerance'] * 100:.1f}".replace(".0", "").replace(".", ",") + "%",
        "sheets": _sheets(data), "goals_year_url": goals_url,
        "ritual": _ritual(company, company_current, context["actions_url"], goals_url, f"{reverse('dashesCommitteeMinutes')}?ano={year}&mes={month}"),
        "page_config": {
            "detail_url": reverse("dashesCommitteeDetail"), "note_url": reverse("dashesCommitteeNoteSave"),
            "actions_url": reverse("dashesCommitteeActions"), "goals_url": goals_url, "save_url": reverse("dashesCommitteeGoalsSave"),
            # Na visão de uma filial a tela é só leitura: metas digitadas, justificativas e o fechamento são da empresa.
            "year": year, "month": month, "can_edit": _can_edit(request.user) and branch is None, "today": today.isoformat(), **_choices(),
            "close": close, "branch": committee.branch_json(branch),
        },
    })
    return render(request, "tiqueue/maxisys/committee_panel.html", context)


def _sheets(data):
    """Mini abas do Painel, na ordem da planilha: o painel, uma por indicador (com o status), os dados e o roteiro."""
    sheets = [{"key": "painel", "label": "Painel", "kind": "painel"}]
    for row in data["rows"]:
        sheets.append({"key": row["key"], "label": row["tab"], "kind": "indicador", "status": row["status"], "status_label": row["status_label"],
                       "pending": row["note_required"] and not row["note"]["text"]})
    sheets.append({"key": "dados", "label": "Dados", "kind": "dados"})
    sheets.append({"key": "roteiro", "label": "Roteiro", "kind": "roteiro"})
    return sheets


def _ritual(data, current, actions_url, goals_url, minutes_url):
    """O roteiro de `committee.ritual` com os alvos resolvidos: aba desta tela (#aba=…) ou outra tela."""
    result = committee.ritual(data, current)
    pages = {"acoes": actions_url, "metas": goals_url, "ata": minutes_url}

    def resolve(item):
        target = item.get("target") or ""
        kind, _sep, key = target.partition(":")
        item["tab"] = key if kind == "aba" else ""
        item["href"] = f"#aba={key}" if kind == "aba" else pages.get(key, "")

    for moment in result["moments"]:
        for block in moment["blocks"]:
            resolve(block)
    for check in result["checks"]:
        resolve(check)
    return result


def _notes_section(year, months, net, customers=None, branch=None):
    lines = budget_panel.invoice_detail(year, months, [branch] if branch else [], [], [], customers or [], net=net)
    shown = lines[: budget_panel.MAX_INVOICE_LINES]
    return {
        "key": "notas",
        "label": "Notas fiscais" + (f" (as {len(shown)} mais recentes)" if len(lines) > len(shown) else ""),
        "columns": [
            {"key": "invoice", "label": "Nota", "nowrap": True},
            {"key": "date", "label": "Emissão", "type": "date", "nowrap": True},
            {"key": "customer_name", "label": "Cliente", "sub": "customer"},
            {"key": "rep", "label": "Representante"},
            {"key": "unit", "label": "Unidade"},
            {"key": "group", "label": "Grupo", "sub": "family"},
            {"key": "product", "label": "Produto", "wrap": True},
            {"key": "order", "label": "Pedido"},
            {"key": "kg", "label": "Kg", "type": "kg", "total": True, "strong": True},
            committee.order_kg_column(label="Kg do pedido"),
            {"key": "value", "label": "Valor", "type": "money", "total": True},
            committee.order_value_column(),
        ],
        "rows": shown,
        "sort": {"key": "date", "dir": "desc"},
        "groupBy": ["customer_name", "rep", "unit", "group", "invoice"],
        "empty": "Nenhuma nota neste ponto.",
    }


@_dashes_access_required(SLUG)
def dashesCommitteeDetail(request):
    """"Expandir dados" de um indicador num mês (ou de janeiro até o mês) ou de um cliente do top 100."""
    today = date.today()
    year = _int(request.GET.get("ano")) or today.year
    month = _int(request.GET.get("mes")) or committee.default_month(year, today)
    if not 2000 <= year <= today.year + 1 or not 1 <= month <= 12:
        return JsonResponse({"error": "Ano ou mês inválido."}, status=400)
    indicator = request.GET.get("indicador") or ""
    root = request.GET.get("grupo") or ""
    by_part = request.GET.get("composicao") == "1"
    if not root and not by_part and indicator not in committee.INDICATOR_BY_KEY:
        return JsonResponse({"error": "Indicador desconhecido."}, status=400)
    months = list(range(1, month + 1)) if request.GET.get("acumulado") == "1" else [month]
    branch = _branch(request)
    try:
        facts = committee.load_facts(year, today, branch)
        _goals, basis, _sources = committee.goal_series(year)
        net = basis == sales_budget.BASIS_NET
        if by_part:
            # Composição do mês dos 9 indicadores contra o mesmo mês do ano anterior (abas dos indicadores).
            return JsonResponse(committee.composition(facts, year, month, basis, _profile_url))
        if root:
            result = committee.customer_drill(facts, root, year, month, basis, _profile_url)
            if result is None:
                return JsonResponse({"error": "Cliente não encontrado."}, status=404)
            result["sections"].append(_notes_section(year, months, net, result.pop("codes"), branch))
        else:
            result = committee.drill(facts, indicator, year, months, basis, _profile_url)
            if indicator in ("faturamento", "peso", "ticket", "preco"):
                result["sections"].append(_notes_section(year, months, net, branch=branch))
    except Exception as exc:
        return JsonResponse({"error": f"Não foi possível consultar o ERP Senior: {exc}"}, status=502)
    if branch is not None:
        # Na visão de uma filial, o título do detalhe diz que os números são só dela.
        result["title"] = f"{result.get('title') or ''} · filial {committee.branch_json(branch)['name']}"
    return JsonResponse(result)


@require_POST
@_dashes_access_required(SLUG)
def dashesCommitteeNoteSave(request):
    payload = _json(request)
    if payload is None:
        return JsonResponse({"error": "Pedido inválido."}, status=400)
    year, month, indicator = _int(payload.get("ano")), _int(payload.get("mes")), str(payload.get("indicador") or "")
    # Além das justificativas dos 9 indicadores, grava os participantes e as observações da ata do mês.
    known = indicator in committee.INDICATOR_BY_KEY or indicator == committee.MINUTES_KEY
    if not known or year is None or not 2000 <= year <= 2100 or month is None or not 1 <= month <= 12:
        return JsonResponse({"error": "Indicador, ano ou mês inválido."}, status=400)
    closed = committee.close_of(year, month)
    if closed:
        return JsonResponse({"error": committee.closed_message(closed), "closed": committee.close_json(closed)}, status=409)
    # Agrupamento ("O que explica o mês"): família, representante, unidade ou cliente, com o item e o nome.
    dimension = str(payload.get("dimensao") or "").strip()
    item = str(payload.get("item") or "").strip()[:40]
    item_label = str(payload.get("item_label") or "").strip()[:160]
    if dimension and (dimension not in committee.COMPOSITION_DIMS or not item or indicator not in committee.INDICATOR_BY_KEY):
        return JsonResponse({"error": "Agrupamento inválido."}, status=400)
    if not dimension:
        item = item_label = ""
    text = str(payload.get("texto") or "").strip()
    if len(text) > MAX_TEXT:
        return JsonResponse({"error": f"A justificativa passa de {MAX_TEXT} caracteres."}, status=400)
    if not text and not dimension and indicator in committee.INDICATOR_BY_KEY:
        # Obrigatória só no que está abaixo da meta ("Abaixo" ou "Atenção"); no alvo ou sem meta, é opcional.
        try:
            status = committee.month_status(year, month, date.today()).get(indicator)
        except Exception:
            status = None  # sem o ERP não dá para saber o status: a tela já cobra a justificativa
        if committee.note_required(status):
            label = committee.INDICATOR_BY_KEY[indicator]["label"]
            return JsonResponse({"error": f"A justificativa é obrigatória: {label} está em \"{committee.STATUS_LABELS[status]}\" "
                                          f"(abaixo da meta) em {committee.MONTH_NAMES[month - 1]} de {year}. Escreva o fato e o número."}, status=400)
    user = request.user if request.user.is_authenticated else None
    existing = CommitteeNote.objects.filter(year=year, month=month, indicator=indicator, dimension=dimension, item=item).first()
    action_number = existing.action_number if existing else None
    plan = payload.get("plano")
    raw_action = payload.get("acao") if indicator != committee.MINUTES_KEY else None
    action_item = None
    if plan is not None and indicator != committee.MINUTES_KEY:
        # A ação (plano ou decisão) é registrada junto da justificativa: sem número para digitar.
        if not isinstance(plan, dict):
            return JsonResponse({"error": "Ação em formato inválido."}, status=400)
        info = committee.INDICATOR_BY_KEY[indicator]
        subject = f"{info['tab']}{f' · {item_label}' if dimension else ''} · {committee.MONTHS_SHORT[month - 1]}/{year}"
        data, errors = _clean_action({
            "data_comite": plan.get("data_comite") or date.today().isoformat(), "tipo": plan.get("tipo") or CommitteeAction.KIND_PLAN,
            "origem": plan.get("origem") or "indicador", "indicador": indicator, "assunto": str(plan.get("assunto") or subject)[:160],
            "descricao": plan.get("descricao"), "responsavel": plan.get("responsavel"), "diretoria": plan.get("diretoria") or "comercial",
            "prazo": plan.get("prazo"), "status": plan.get("status") or CommitteeAction.STATUS_OPEN, "resultado": plan.get("resultado"),
        })
        if errors:
            return JsonResponse({"error": "Ação: " + " ".join(errors)}, status=400)
        action_item, error = _store_action(data, action_number, user)
        if error:
            return JsonResponse({"error": error}, status=409)
        action_number = action_item.number
    elif raw_action not in (None, ""):
        # Ligação a uma ação que já existe, pelo número (compatibilidade com a tela antiga).
        action_number = _int(raw_action)
        if action_number is None:
            return JsonResponse({"error": "Nº da ação inválido."}, status=400)
        if not CommitteeAction.objects.filter(number=action_number).exists():
            return JsonResponse({"error": f"A ação nº {action_number} não existe na lista de Ações e Decisões."}, status=400)
    note, _created = CommitteeNote.objects.update_or_create(
        year=year, month=month, indicator=indicator, dimension=dimension, item=item,
        defaults={"text": text, "item_label": item_label, "action_number": action_number, "updated_by": user},
    )
    if action_item is None and note.action_number:
        action_item = CommitteeAction.objects.filter(number=note.action_number).first()
    return JsonResponse({
        "ok": True,
        "note": {"text": note.text, "action": note.action_number, "by": _who(request.user), "at": timezone.localtime(note.updated_at).strftime("%d/%m/%Y %H:%M"),
                 "indicator": indicator, "dimension": dimension, "item": item, "item_label": item_label},
        "action": committee.action_brief(action_item, date.today()) if action_item else None,
    })


def _store_action(data, number, user):
    """Grava a ação: a de `number` (atualiza) ou uma nova, com o próximo número. Devolve (ação, erro)."""
    if number:
        item = CommitteeAction.objects.filter(number=number).first()
        if item is None:
            return None, f"A ação nº {number} não existe."
        was_done = item.status == CommitteeAction.STATUS_DONE
        for field, value in data.items():
            setattr(item, field, value)
        item.updated_by = user
        if item.status == CommitteeAction.STATUS_DONE and not was_done:
            item.completed_at = timezone.now()
        elif item.status != CommitteeAction.STATUS_DONE:
            item.completed_at = None
        item.save()
        item.refresh_from_db()
        return item, None
    for _attempt in range(3):
        try:
            with transaction.atomic():
                next_number = (CommitteeAction.objects.aggregate(top=Max("number"))["top"] or 0) + 1
                item = CommitteeAction.objects.create(
                    number=next_number, created_by=user, updated_by=user,
                    completed_at=timezone.now() if data["status"] == CommitteeAction.STATUS_DONE else None, **data,
                )
            item.refresh_from_db()
            return item, None
        except IntegrityError:
            continue
    return None, "Não foi possível numerar a ação. Tente de novo."


@require_POST
@_dashes_access_required(SLUG)
def dashesCommitteeMonthClose(request):
    """Fecha o mês (botão "Fechar o mês", com confirmação). Depois disso nada do mês muda: justificativas, observações
    da ata, metas e números digitados. O real, a meta e o status dos 9 indicadores ficam os da foto tirada agora.
    Permanente: não há como reabrir pela tela. Só mês que já terminou e com todas as justificativas obrigatórias."""
    if not _can_edit(request.user):
        return JsonResponse({"error": NO_CLOSE}, status=403)
    payload = _json(request)
    if payload is None:
        return JsonResponse({"error": "Pedido inválido."}, status=400)
    year, month = _int(payload.get("ano")), _int(payload.get("mes"))
    if year is None or not 2000 <= year <= 2100 or month is None or not 1 <= month <= 12:
        return JsonResponse({"error": "Ano ou mês inválido."}, status=400)
    if payload.get("confirmado") is not True:
        return JsonResponse({"error": "Confirme o fechamento do mês."}, status=400)
    existing = committee.close_of(year, month)
    if existing:
        return JsonResponse({"error": committee.closed_message(existing), "closed": committee.close_json(existing)}, status=409)
    today = date.today()
    try:
        data = committee.panel_data(year, month, today)
    except Exception as exc:
        return JsonResponse({"error": f"Não foi possível consultar o ERP Senior: {exc}"}, status=502)
    check = committee.close_check(data, today)
    if not check["can_close"]:
        return JsonResponse({"error": check["reason"], "missing": check["missing"]}, status=400)
    try:
        # A foto de cada filial vai junto: o filtro de filial mostra o mês fechado como estava no fechamento.
        units = {code: committee.panel_data(year, month, today, code) for code, _name in committee.BRANCHES}
    except Exception as exc:
        return JsonResponse({"error": f"Não foi possível consultar o ERP Senior: {exc}"}, status=502)
    user = request.user if request.user.is_authenticated else None
    try:
        with transaction.atomic():
            item = CommitteeMonthClose.objects.create(year=year, month=month, snapshot=committee.close_snapshot(data, units), closed_by=user)
    except IntegrityError:
        existing = committee.close_of(year, month)
        return JsonResponse({"error": committee.closed_message(existing) if existing else "O mês acabou de ser fechado.",
                             "closed": committee.close_json(existing)}, status=409)
    item.refresh_from_db()
    return JsonResponse({"ok": True, "closed": committee.close_json(item)})


# ---------------------------------------------------------------------------
# Ata do comitê
# ---------------------------------------------------------------------------

@_dashes_access_required(SLUG)
def dashesCommitteeMinutes(request):
    """Ata da reunião: o resultado do mês analisado, os desvios com o plano, as ações e decisões abertas na data da
    reunião, as pendências anteriores e o mês corrente. Pronta para imprimir ou salvar em PDF."""
    today = date.today()
    years, year, month = _year_month(request, today)
    try:
        meeting = committee.parse_date(request.GET.get("data")) or today
    except ValueError:
        meeting = today
    page_url = reverse("dashesCommitteeMinutes")
    chips = _month_chips(page_url, year, month, today)
    for chip in chips:
        chip["url"] += f"&data={meeting.isoformat()}"
    dates = sorted({item for item in CommitteeAction.objects.values_list("committee_date", flat=True)} | {today}, reverse=True)[:8]
    context = {
        **_maxisys_shell(request, SLUG, TITLE),
        "committee_page": "minutes", "nav": _nav("minutes", year, month), "years": years, "year": year, "month": month,
        "month_chips": chips, "page_url": page_url, "meeting": meeting, "meeting_dates": dates, "today": today, "data_error": None,
        "panel_url": f"{reverse('dashesCommitteePanel')}?ano={year}&mes={month}", "actions_url": reverse("dashesCommitteeActions"),
    }
    try:
        data = committee.panel_data(year, month, today)
        current = committee.current_month_summary(today) if year == today.year else None
    except Exception as exc:
        context["data_error"] = f"Não foi possível consultar o ERP Senior: {exc}"
        return render(request, "tiqueue/maxisys/committee_minutes.html", context)
    actions = [_action_json(item, today) for item in CommitteeAction.objects.select_related("created_by", "updated_by").order_by("number")]
    note = CommitteeNote.objects.filter(year=year, month=month, indicator=committee.MINUTES_KEY).select_related("updated_by").first()
    for chip in chips:
        chip["closed"] = chip["number"] in data["closed_months"]
    close = _close_config(request, data, today)
    context.update({
        "close": close,
        "minutes": committee.minutes(data, meeting, actions, current), "tolerance_label": f"{data['tolerance'] * 100:.1f}".replace(".0", "").replace(".", ",") + "%",
        "basis_label": data["basis_label"], "generated_at": timezone.localtime().strftime("%d/%m/%Y %H:%M"), "generated_by": _who(request.user),
        "minutes_note": {"text": note.text if note else "", "by": _who(note.updated_by) if note else "",
                         "at": timezone.localtime(note.updated_at).strftime("%d/%m/%Y %H:%M") if note else ""},
        "page_config": {"note_url": reverse("dashesCommitteeNoteSave"), "year": year, "month": month, "key": committee.MINUTES_KEY,
                        "tolerance": data["tolerance"], "close": close},
    })
    return render(request, "tiqueue/maxisys/committee_minutes.html", context)


# ---------------------------------------------------------------------------
# Ações e decisões
# ---------------------------------------------------------------------------

def _action_json(item, today):
    return {
        "number": item.number, "committee_date": item.committee_date.isoformat(), "kind": item.kind, "kind_label": item.get_kind_display(),
        "origin": item.origin, "origin_label": item.get_origin_display(), "subject": item.subject, "indicator": item.indicator,
        "description": item.description, "responsible": item.responsible, "board": item.board, "board_label": item.get_board_display(),
        "deadline": item.deadline.isoformat(), "status": item.status, "status_label": item.get_status_display(), "result": item.result,
        "overdue": item.status not in CommitteeAction.CLOSED and item.deadline < today,
        "updated": f"{_who(item.updated_by or item.created_by)} · {timezone.localtime(item.updated_at).strftime('%d/%m/%Y %H:%M')}" if item.updated_at else "",
    }


def _choices():
    return {
        "kinds": [{"value": value, "label": label} for value, label in CommitteeAction.KIND_CHOICES],
        "origins": [{"value": value, "label": label} for value, label in CommitteeAction.ORIGIN_CHOICES],
        "boards": [{"value": value, "label": label} for value, label in CommitteeAction.BOARD_CHOICES],
        "statuses": [{"value": value, "label": label} for value, label in CommitteeAction.STATUS_CHOICES],
        "indicators": [{"value": item["key"], "label": item["label"]} for item in committee.INDICATORS],
    }


@_dashes_access_required(SLUG)
def dashesCommitteeActions(request):
    today = date.today()
    items = [_action_json(item, today) for item in CommitteeAction.objects.select_related("created_by", "updated_by").order_by("-number")]
    if request.GET.get("formato") == "json":
        return JsonResponse({"actions": items})
    context = {
        **_maxisys_shell(request, SLUG, TITLE),
        "committee_page": "actions", "nav": _nav("actions", today.year), "actions": items, "today": today,
        "page_config": {"save_url": reverse("dashesCommitteeActionSave"), "today": today.isoformat(), **_choices(),
                        "prefill": {"subject": request.GET.get("assunto", "")[:160], "indicator": request.GET.get("indicador", "")}},
        "actions_payload": items,
    }
    return render(request, "tiqueue/maxisys/committee_actions.html", context)


def _clean_action(payload):
    errors = []
    data = {}
    try:
        data["committee_date"] = committee.parse_date(payload.get("data_comite")) or date.today()
    except ValueError as exc:
        errors.append(str(exc))
    try:
        data["deadline"] = committee.parse_date(payload.get("prazo"))
        if data["deadline"] is None:
            errors.append("Informe o prazo.")
    except ValueError as exc:
        errors.append(str(exc))
    for field, key, choices in (("kind", "tipo", CommitteeAction.KIND_CHOICES), ("origin", "origem", CommitteeAction.ORIGIN_CHOICES),
                                ("board", "diretoria", CommitteeAction.BOARD_CHOICES), ("status", "status", CommitteeAction.STATUS_CHOICES)):
        value = str(payload.get(key) or "")
        if value not in {item for item, _label in choices}:
            errors.append(f"Escolha {dict((('tipo', 'o tipo'), ('origem', 'a origem'), ('diretoria', 'a diretoria'), ('status', 'o status')))[key]}.")
        data[field] = value
    for field, key, size, label in (("subject", "assunto", 160, "o assunto"), ("description", "descricao", MAX_TEXT, "o que fazer ou decidir"),
                                    ("responsible", "responsavel", 120, "o responsável")):
        value = str(payload.get(key) or "").strip()
        if not value:
            errors.append(f"Informe {label}.")
        elif len(value) > size:
            errors.append(f"O campo {label} passa de {size} caracteres.")
        data[field] = value
    indicator = str(payload.get("indicador") or "")
    data["indicator"] = indicator if indicator in committee.INDICATOR_BY_KEY else ""
    result = str(payload.get("resultado") or "").strip()
    if len(result) > MAX_TEXT:
        errors.append(f"O resultado passa de {MAX_TEXT} caracteres.")
    data["result"] = result
    if data.get("status") == CommitteeAction.STATUS_DONE and not result:
        errors.append("Ao concluir, escreva o resultado (o que foi feito ou decidido).")
    return data, errors


@require_POST
@_dashes_access_required(SLUG)
def dashesCommitteeActionSave(request):
    payload = _json(request)
    if payload is None:
        return JsonResponse({"error": "Pedido inválido."}, status=400)
    data, errors = _clean_action(payload)
    if errors:
        return JsonResponse({"error": " ".join(errors)}, status=400)
    item, error = _store_action(data, _int(payload.get("numero")), request.user if request.user.is_authenticated else None)
    if error:
        return JsonResponse({"error": error}, status=404 if "não existe" in error else 409)
    return JsonResponse({"ok": True, "action": _action_json(item, date.today())})


# ---------------------------------------------------------------------------
# Top 100 clientes
# ---------------------------------------------------------------------------

@_dashes_access_required(SLUG)
def dashesCommitteeTopCustomers(request):
    today = date.today()
    # Padrão: de janeiro até o último mês fechado (comparação justa com o mesmo período do ano anterior).
    years, year, month = _year_month(request, today)
    branch = _branch(request)
    page_url = reverse("dashesCommitteeTopCustomers")
    context = {
        **_maxisys_shell(request, SLUG, TITLE),
        "committee_page": "top", "nav": _nav("top", year, month, branch), "years": years, "year": year, "month": month,
        "month_chips": _month_chips(page_url, year, month, today, branch=branch), "page_url": page_url, "data_error": None,
        "branch": committee.branch_json(branch), "branch_chips": _branch_chips(page_url, year, month, branch), "branch_query": _branch_query(branch),
        "period_label": f"janeiro a {committee.MONTH_NAMES[month - 1]} de {year}" if month > 1 else f"janeiro de {year}",
    }
    try:
        facts = committee.load_facts(year, today, branch)
        _goals, basis, _sources = committee.goal_series(year)
        data = committee.top_customers(facts, year, month, basis)
    except Exception as exc:
        message = f"Não foi possível consultar o ERP Senior: {exc}"
        if request.GET.get("formato") == "json":
            return JsonResponse({"error": message}, status=502)
        context["data_error"] = message
        return render(request, "tiqueue/maxisys/committee_top.html", context)
    for row in data["rows"]:
        row["href"] = _profile_url(row["main"]) if row.get("main") else None
    if request.GET.get("formato") == "json":
        return JsonResponse(data)
    context.update({
        "data": data, "basis_label": sales_budget.BASIS_LABELS.get(basis, basis),
        "page_config": {"detail_url": reverse("dashesCommitteeDetail"), "year": year, "month": month, "branch": committee.branch_json(branch)},
        "top_payload": data["rows"], "top_summary": {key: value for key, value in data.items() if key != "rows"},
    })
    return render(request, "tiqueue/maxisys/committee_top.html", context)


# ---------------------------------------------------------------------------
# Metas e dados
# ---------------------------------------------------------------------------

GAPS = [
    ("Faturamento: base", "A planilha pede definir a base (com ou sem IPI, com ou sem bonificação). O ConnectMX usa o valor bruto da nota "
     "menos a devolução, sem IPI e só transações de venda (bonificação fora), no recorte do orçamento: bate com a planilha (0,4% de diferença "
     "média de jan/2024 a fev/2026). Confirmar."),
    ("Clientes perdidos", "Pela regra da planilha (completou 3 meses sem compra no mês) o ERP dá cerca de 40 grupos por mês; a planilha tem "
     "de 8 a 27. Nenhuma variante testada reproduz a série (contar só quem comprava todo mês aproxima, mas não fecha). Validar a regra."),
    ("Clientes novos", "Mesma ordem de grandeza da planilha, mas com diferença mês a mês (36% na média). Confirmar se \"novo\" é a primeira "
     "compra do grupo (raiz do CNPJ) ou do código do cliente."),
    ("Positivação", "A planilha conta clientes pelo nome ou grupo; o ConnectMX conta grupos de empresas (raiz do CNPJ), a 4% da planilha."),
    ("Metas dos outros indicadores", "A planilha só tem meta de faturamento e peso, e são as mesmas do orçamento de 2026, mês a mês "
     "(R$ 316.377.276 e 14.682.528 kg no ano). Positivação, novos, reativação, perdidos e pedidos estão em branco na planilha: "
     "precisam de meta digitada abaixo; ticket e preço saem delas."),
    ("Oportunidades abertas (valor ponderado)", "Não existe no ERP nem no ConnectMX (não há funil de oportunidades): digitar o valor da "
     "Revisão Semanal abaixo ou no botão \"Preencher\" do mês corrente, no Painel, ou ligar a uma fonte de CRM."),
    ("Pedidos em risco", "A Revisão Semanal não tem definição: digite o valor dela abaixo ou no botão \"Preencher\" do Painel. "
     "Sem o valor digitado, o painel mostra os pedidos em atraso (itens em aberto com entrega vencida)."),
    ("Faturamento e peso sem orçamento", "Nos meses sem meta no orçamento (por exemplo, um ano ainda não carregado em Metas de Vendas), "
     "a meta pode ser digitada abaixo; onde o orçamento tem meta, ela vale e a célula fica travada."),
    ("Real 2026 (mar a out)", "Faltava na planilha; o ConnectMX traz direto do ERP."),
    ("Reativação", "Nunca foi medida na planilha; o ConnectMX calcula do ERP (comprou no mês depois de 3 meses ou mais sem comprar)."),
]


@_dashes_access_required(SLUG)
def dashesCommitteeGoals(request):
    today = date.today()
    years = committee.available_years(today) + ([today.year + 1] if today.year + 1 not in committee.available_years(today) else [])
    year = _int(request.GET.get("ano"))
    if year not in years:
        year = today.year
    data_error = None
    erp = {"faturamento": [None] * 12, "peso": [None] * 12, "basis": sales_budget.BASIS_GROSS, "sources": {}}
    try:
        erp = committee.erp_goals(year)
    except Exception as exc:
        data_error = f"Não foi possível ler as metas de faturamento e peso no ERP Senior: {exc}"
    manual = committee.manual_payload(year, {"budget": {"faturamento": list(erp["faturamento"]), "peso": list(erp["peso"])}})
    closed = [committee.close_json(item) for _month, item in sorted(committee.closed_months(year).items())]
    rows = [{"key": key, "label": item["label"], "unit": item["unit"], "values": item["values"], "locked": item["locked"], "budget": item["budget"],
             "note": next((note for note in reversed(item["notes"]) if note), "")}
            for key, item in manual["goals"].items()]
    weekly = [{"key": name, "label": item["label"], "unit": item["unit"], "values": item["values"], "notes": item["notes"]}
              for name, item in manual["weekly"].items()]
    context = {
        **_maxisys_shell(request, SLUG, TITLE),
        "committee_page": "goals", "nav": _nav("goals", year), "years": years, "year": year, "months": committee.MONTHS_SHORT, "data_error": data_error,
        "erp_rows": [
            {"label": "Faturamento (R$)", "values": erp["faturamento"], "unit": "money"},
            {"label": "Peso (kg)", "values": erp["peso"], "unit": "kg"},
        ],
        "erp_basis": sales_budget.BASIS_LABELS.get(erp["basis"], erp["basis"]), "erp_sources": erp.get("sources", {}),
        "gaps": GAPS, "sales_goals_url": reverse("dashesSalesGoalsPage"), "can_edit": _can_edit(request.user),
        "page_config": {
            "save_url": reverse("dashesCommitteeGoalsSave"), "year": year, "rows": rows, "weekly": weekly, "tolerance": committee.tolerance(),
            "closed": closed,
            "can_edit": _can_edit(request.user),
        },
    }
    return render(request, "tiqueue/maxisys/committee_goals.html", context)


def _manual_cells(raw, label, errors):
    """Valores digitados de uma chave: lista de 12 (o ano inteiro) ou {mês: valor} (só esses meses) → [(mês, Decimal ou None)]."""
    if isinstance(raw, dict):
        items = []
        for month_text, value in raw.items():
            month = _int(month_text)
            if month is None or not 1 <= month <= 12:
                errors.append(f"{label}: mês inválido ({month_text}).")
                continue
            items.append((month, value))
    elif isinstance(raw, (list, tuple)):
        items = list(enumerate(list(raw)[:12], start=1))
    else:
        errors.append(f"{label}: formato inválido.")
        return []
    cells = []
    for month, value in items:
        try:
            cells.append((month, committee.parse_number(value)))
        except ValueError as exc:
            errors.append(f"{label} {committee.MONTHS_SHORT[month - 1]}: {exc}")
    return cells


@require_POST
@_dashes_access_required(SLUG)
def dashesCommitteeGoalsSave(request):
    """Grava o que não sai de consulta: metas (`metas`: {indicador: valores}), números da Revisão Semanal
    (`oportunidades`, `pedidos_risco`), a observação de cada um (`notas`: {chave: texto}) e a tolerância. Valores:
    lista de 12 meses ou {mês: valor} (só esses meses); vazio apaga o mês. Serve a "Metas e dados" e ao botão
    "Preencher" do Painel. Só para quem tem a permissão de editar metas e dados do comitê (ou é administrador)."""
    if not _can_edit(request.user):
        return JsonResponse({"error": NO_EDIT}, status=403)
    payload = _json(request)
    if payload is None:
        return JsonResponse({"error": "Pedido inválido."}, status=400)
    year = _int(payload.get("ano"))
    if year is None or not 2000 <= year <= 2100:
        return JsonResponse({"error": "Ano inválido."}, status=400)
    cells = []
    errors = []
    goals = payload.get("metas") or {}
    if not isinstance(goals, dict):
        return JsonResponse({"error": "Metas em formato inválido."}, status=400)
    for key in committee.MANUAL_GOALS:
        if goals.get(key) is not None:
            cells += [(f"meta.{key}", month, value) for month, value in _manual_cells(goals[key], committee.INDICATOR_BY_KEY[key]["label"], errors)]
    for name, key in committee.WEEKLY.items():
        if payload.get(name) is not None:
            cells += [(key, month, value) for month, value in _manual_cells(payload[name], committee.WEEKLY_LABELS[name], errors)]
    unknown = sorted(set(goals) - set(committee.MANUAL_GOALS))
    if unknown:
        errors.append(f"Indicador sem meta digitável: {', '.join(unknown)}.")
    notes = {}
    for name, raw in (payload.get("notas") or {}).items():
        key = f"meta.{name}" if name in committee.MANUAL_GOALS else committee.WEEKLY.get(name)
        note = str(raw or "").strip()
        if key is None:
            errors.append(f"Observação de um item desconhecido: {name}.")
        elif len(note) > committee.MAX_NOTE:
            errors.append(f"A observação passa de {committee.MAX_NOTE} caracteres.")
        else:
            notes[key] = note
    limit = None
    if payload.get("tolerancia") not in (None, ""):
        try:
            limit = committee.parse_number(payload.get("tolerancia"))
            if limit is not None and not 0 <= limit <= 100:
                errors.append("A tolerância vai de 0 a 100%.")
            elif limit is not None:
                limit = limit / 100
        except ValueError as exc:
            errors.append(f"Tolerância: {exc}")
    if any(value is not None and value < 0 for _key, _month, value in cells):
        errors.append("Metas e valores não podem ser negativos.")
    if errors:
        return JsonResponse({"error": " ".join(errors)}, status=400)
    # Meses fechados: o valor guardado fica como está (o mesmo valor reenviado pela tela é ignorado; mudar é recusado).
    closed = committee.closed_months(year)
    if closed:
        stored = {(item.key, item.month): item.value for item in CommitteeValue.objects.filter(year=year, month__in=list(closed))}
        touched = sorted({month for key, month, value in cells if month in closed and stored.get((key, month)) != value})
        if touched:
            names = [f"{committee.MONTH_NAMES[month - 1]} de {year}" for month in touched]
            return JsonResponse({"error": f"{', '.join(names).capitalize()} {'está fechado' if len(names) == 1 else 'estão fechados'}: "
                                          "as metas e os números do mês não mudam mais."}, status=409)
        cells = [cell for cell in cells if cell[1] not in closed]
    user = request.user if request.user.is_authenticated else None
    changed = 0
    with transaction.atomic():
        for key, month, value in cells:
            if value is None:
                changed += CommitteeValue.objects.filter(year=year, month=month, key=key).delete()[0]
                continue
            note = notes.get(key)
            item, created = CommitteeValue.objects.get_or_create(
                year=year, month=month, key=key, defaults={"value": value, "note": note or "", "updated_by": user})
            if created:
                changed += 1
            elif item.value != value or (note is not None and item.note != note):
                item.value, item.updated_by = value, user
                if note is not None:
                    item.note = note
                item.save(update_fields=["value", "note", "updated_by", "updated_at"])
                changed += 1
        if limit is not None:
            item, created = CommitteeValue.objects.get_or_create(year=0, month=0, key=committee.TOLERANCE_KEY, defaults={"value": limit, "updated_by": user})
            if not created and item.value != limit:
                item.value, item.updated_by = limit, user
                item.save(update_fields=["value", "updated_by", "updated_at"])
                changed += 1
            elif created:
                changed += 1
    return JsonResponse({"ok": True, "changed": changed})
