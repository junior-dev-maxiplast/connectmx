"""
Comitê Comercial do Dashes: os 9 indicadores mensais da planilha "Comitê Comercial - Maxiplast", com o real
do ERP, a meta, os dois anos anteriores e o status, mais justificativas, ações e decisões.

Regras, calibradas contra os números digitados na planilha (jan/2024 a fev/2026):

- Recorte: o do orçamento do PBIX (`budget_panel.classify`): empresa 1, grupos de produto com meta (sem
  aparas, refugo e subprodutos), sem ISOLAX e sem os clientes do grupo. Faturamento = valor bruto da nota
  menos a devolução (VL_FAT-DEV); peso = peso líquido menos a devolução. Assim o faturamento fica, na média
  dos meses, a 0,4% da planilha, o peso a 1,1% e o nº de pedidos a 1,7%.
- Cliente = grupo de empresas: a raiz do CNPJ (8 dígitos) ou o CPF. Contando por código, a positivação
  passava 45% da planilha; por raiz do CNPJ fica a 4%.
- Positivação: grupos com faturamento no mês. Novo: a primeira compra do grupo (qualquer produto da
  empresa 1) foi no mês. Reativação: comprou no mês, não comprou nos 3 meses anteriores e já tinha
  comprado antes. Perdido: a última compra foi no 3º mês antes, ou seja, completou 3 meses sem compra no mês.
- Nº de pedidos: pedidos (empresa-filial-número) com nota no mês. Ticket médio = faturamento ÷ pedidos;
  preço médio = faturamento ÷ peso.
- Status (o da planilha): No alvo se R/M ≥ 0 (≤ 0 nos indicadores "quanto menor, melhor"); Atenção até a
  tolerância (5%); Abaixo além dela; Sem meta; Sem dado. O mês em andamento não recebe status.
- Acumulado: soma (faturamento, peso, novos, reativação, pedidos), média (positivação e perdidos) ou a
  razão das somas (ticket e preço).

Metas: faturamento e peso vêm das metas do ano (`sales_budget.year_goals`: USU_TORCMET ou o orçamento do
PBIX); as dos outros indicadores são digitadas na tela "Metas e dados" (`CommitteeValue`).
"""

import calendar
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from . import budget_panel
from . import commercial_dna as dna
from . import panels, sales_budget

_RATIO = dna._RETURN_RATIO_SQL
LOOKBACK = 4  # meses antes de janeiro do ano mais antigo: perdidos e reativação olham 3 meses para trás
FACTS_SECONDS = 10 * 60
GOALS_SECONDS = 10 * 60
TOLERANCE_KEY = "config.tolerancia"
TOLERANCE_DEFAULT = 0.05
OPPORTUNITIES_KEY = "semanal.oportunidades"
MONTH_NAMES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
MONTHS_SHORT = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]

# Filtro de filial das telas: as unidades do orçamento ("FILIAL ORÇ" do PBIX, `commercial_dna.BUDGET_UNITS`), onde
# cada linha de nota já cai (`budget_panel.classify`). As cores ficam em committee.css (matriz azul, ráfia verde,
# serafina vermelho). Na visão de uma filial a meta é a do orçamento dela; metas digitadas, Revisão Semanal,
# justificativas, ações e o fechamento do mês são da empresa toda.
BRANCHES = list(dna.BUDGET_UNITS.items())


def parse_branch(value):
    """Filial do filtro (?filial=<código da unidade>): o código, ou None (empresa toda) se vazio ou desconhecido."""
    text = str(value if value is not None else "").strip()
    code = int(text) if text.isdigit() else None
    return code if code in dna.BUDGET_UNITS else None


def branch_json(unit):
    return {"code": unit, "name": dna.BUDGET_UNITS[unit]} if unit in dna.BUDGET_UNITS else None

LINES_SQL = f"""
SELECT MES, EMPRESA, FILIAL, PEDIDO, CLIENTE, REPRESENTANTE, FILIAL_PRODUCAO, FAMILIA, BI_LAMINADO, SERAFINA,
       SUM(PESO) AS PESO, SUM(BRUTO) AS BRUTO, SUM(SEM_IMPOSTOS) AS SEM_IMPOSTOS,
       SUM(PEDIDO_PESO) AS PEDIDO_PESO, SUM(PEDIDO_BRUTO) AS PEDIDO_BRUTO, SUM(PEDIDO_SEM_IMPOSTOS) AS PEDIDO_SEM_IMPOSTOS
FROM (
  SELECT TRUNC(N.DATEMI, 'MM') AS MES, N.CODEMP AS EMPRESA, N.CODFIL AS FILIAL, I.NUMPED AS PEDIDO,
         N.CODCLI AS CLIENTE, N.CODREP AS REPRESENTANTE, PI.USU_FILPRD AS FILIAL_PRODUCAO, F.DESFAM AS FAMILIA,
         {panels._BI_SQL} AS BI_LAMINADO, {budget_panel._SERAFINA_SQL} AS SERAFINA,
         NVL(I.PESLIQ, 0) * (1 - {_RATIO}) AS PESO,
         NVL(I.VLRBRU, 0) * (1 - {_RATIO}) AS BRUTO,
         (NVL(I.VLRBRU, 0) - NVL(I.VLRICM, 0) - NVL(I.VLRPIF, 0) - NVL(I.VLRCFF, 0)) * (1 - {_RATIO}) AS SEM_IMPOSTOS,
         {budget_panel.ORDER_COLUMNS_SQL}
  FROM E140NFV N
  JOIN E140IPV I ON I.CODEMP = N.CODEMP AND I.CODFIL = N.CODFIL AND I.CODSNF = N.CODSNF AND I.NUMNFV = N.NUMNFV
  JOIN E001TNS T ON T.CODEMP = I.CODEMP AND T.CODTNS = I.TNSPRO AND T.VENFAT = 'S'
  LEFT JOIN E012FAM F ON F.CODEMP = I.CODEMP AND F.CODFAM = I.CODFAM
  LEFT JOIN E075PRO P ON P.CODEMP = I.CODEMP AND P.CODPRO = I.CODPRO
  LEFT JOIN E120IPD PI ON PI.CODEMP = I.CODEMP AND PI.CODFIL = I.CODFIL AND PI.NUMPED = I.NUMPED AND PI.SEQIPD = I.SEQIPD
  {budget_panel.ORDER_JOIN_SQL}
  WHERE N.SITNFV = '2'
    AND N.CODEMP = 1
    AND N.CODCLI NOT IN (1001, 1002, 1004)
    AND N.DATEMI >= :inicio AND N.DATEMI < :fim
    AND {budget_panel._ISOLAX_SQL}
)
GROUP BY MES, EMPRESA, FILIAL, PEDIDO, CLIENTE, REPRESENTANTE, FILIAL_PRODUCAO, FAMILIA, BI_LAMINADO, SERAFINA
"""

# Todos os clientes que já compraram da empresa 1: primeira e última compra (qualquer produto) e o documento.
CUSTOMERS_SQL = """
SELECT N.CODCLI AS CLIENTE, MIN(N.DATEMI) AS PRIMEIRA, MAX(N.DATEMI) AS ULTIMA,
       MAX(C.NOMCLI) AS NOME, MAX(C.APECLI) AS FANTASIA, MAX(C.CGCCPF) AS DOCUMENTO, MAX(C.TIPCLI) AS TIPO,
       MAX(C.CIDCLI) AS CIDADE, MAX(C.SIGUFS) AS UF
FROM E140NFV N
LEFT JOIN E085CLI C ON C.CODCLI = N.CODCLI
WHERE N.SITNFV = '2'
  AND N.CODEMP = 1
  AND N.CODCLI NOT IN (1001, 1002, 1004)
  AND EXISTS (
    SELECT 1 FROM E140IPV I
    JOIN E001TNS T ON T.CODEMP = I.CODEMP AND T.CODTNS = I.TNSPRO AND T.VENFAT = 'S'
    WHERE I.CODEMP = N.CODEMP AND I.CODFIL = N.CODFIL AND I.CODSNF = N.CODSNF AND I.NUMNFV = N.NUMNFV
  )
GROUP BY N.CODCLI
"""

INDICATORS = [
    {"key": "faturamento", "tab": "Faturamento", "label": "Faturamento (R$)", "unit": "money", "dir": "up", "acc": "sum",
     "definition": "Faturamento macro dos canais de venda no mês: valor bruto da nota menos a devolução, no recorte do orçamento.",
     "source": "ERP Senior: notas de venda da empresa 1, grupos de produto com meta, sem ISOLAX e sem os clientes do grupo."},
    {"key": "peso", "tab": "Peso", "label": "Peso (t)", "unit": "kg", "dir": "up", "acc": "sum",
     "definition": "Quantidade vendida no mês: peso líquido faturado menos a devolução, em toneladas.",
     "source": "ERP Senior: peso faturado, no mesmo recorte do faturamento."},
    {"key": "positivacao", "tab": "Positivação", "label": "Positivação (clientes)", "unit": "int", "dir": "up", "acc": "avg",
     "definition": "Clientes distintos que compraram no mês. Cliente = grupo de empresas (raiz do CNPJ) ou CPF.",
     "source": "ERP Senior: clientes com faturamento no mês."},
    {"key": "novos", "tab": "Clientes novos", "label": "Clientes novos", "unit": "int", "dir": "up", "acc": "sum",
     "definition": "Clientes que fizeram a primeira compra (de qualquer produto) no mês.",
     "source": "ERP Senior: data da primeira nota de venda do grupo."},
    {"key": "reativacao", "tab": "Reativação", "label": "Reativação (clientes)", "unit": "int", "dir": "up", "acc": "sum",
     "definition": "Clientes que estavam 3 meses ou mais sem comprar e voltaram a comprar no mês.",
     "source": "ERP Senior: meses com faturamento de cada cliente (a planilha nunca mediu)."},
    {"key": "perdidos", "tab": "Clientes perdidos", "label": "Clientes perdidos", "unit": "int", "dir": "down", "acc": "avg",
     "definition": "Clientes que completaram 3 meses sem compra no mês: a última compra foi no 3º mês antes. Quanto menor, melhor.",
     "source": "ERP Senior: data da última compra no recorte do orçamento."},
    {"key": "pedidos", "tab": "Nº de pedidos", "label": "Nº de pedidos", "unit": "int", "dir": "up", "acc": "sum",
     "definition": "Pedidos faturados no mês (pedidos com nota no mês).",
     "source": "ERP Senior: pedidos das notas do mês."},
    {"key": "ticket", "tab": "Ticket médio", "label": "Ticket médio (R$/pedido)", "unit": "money", "dir": "up", "acc": "ratio", "ratio": ("faturamento", "pedidos"),
     "definition": "Faturamento ÷ nº de pedidos. Meta = meta de faturamento ÷ meta de pedidos.",
     "source": "Calculado a partir de Faturamento e Nº de pedidos."},
    {"key": "preco", "tab": "Preço médio", "label": "Preço médio (R$/kg)", "unit": "price", "dir": "up", "acc": "ratio", "ratio": ("faturamento", "peso"),
     "definition": "Faturamento ÷ peso. Meta = meta de faturamento ÷ meta de peso.",
     "source": "Calculado a partir de Faturamento e Peso."},
]
INDICATOR_BY_KEY = {item["key"]: item for item in INDICATORS}
INDICATOR_KEYS = [item["key"] for item in INDICATORS]
# Indicadores sem meta no ERP: a meta é digitada na tela "Metas e dados".
TYPED_GOALS = ("positivacao", "novos", "reativacao", "perdidos", "pedidos")
# O pedido ao lado do faturamento e do peso: o valor e o peso originais dos pedidos das notas do mês (no mês da nota,
# rateados pela parte do item que cada nota faturou). Não têm meta nem status: só acompanham o faturado.
ORDER_COMPANIONS = {"faturamento": "pedido_valor", "peso": "pedido_peso"}
ORDER_NOTE = "qtd. pedida × preço (sem IPI) dos pedidos das notas"
ORDER_LABELS = {"faturamento": "Valor do pedido", "peso": "Peso do pedido"}
# O que não sai de consulta e é digitado (botão "Preencher" ou "Metas e dados"): as metas (faturamento e peso só
# nos meses sem meta no orçamento) e os números da Revisão Semanal.
MANUAL_GOALS = ("faturamento", "peso") + TYPED_GOALS
RISK_KEY = "semanal.pedidos_risco"
WEEKLY = {"oportunidades": OPPORTUNITIES_KEY, "pedidos_risco": RISK_KEY}
WEEKLY_LABELS = {"oportunidades": "Oportunidades abertas · valor ponderado (R$)", "pedidos_risco": "Pedidos em risco (R$)"}
MAX_NOTE = 200
# Participantes e observações da ata do mês (CommitteeNote com este "indicador").
MINUTES_KEY = "ata"
# Justificativa do mês: obrigatória no que está abaixo da meta ("Abaixo" ou "Atenção"); opcional no resto,
# inclusive no que está no alvo (vale registrar o que explica um bom resultado).
NOTE_REQUIRED = ("abaixo", "atencao")


def note_required(status):
    return status in NOTE_REQUIRED
STATUS_LABELS = {
    "no_alvo": "No alvo", "atencao": "Atenção", "abaixo": "Abaixo",
    "sem_meta": "Sem meta", "sem_dado": "Sem dado", "andamento": "Em andamento",
}


def month_key(year, month):
    return year * 12 + month - 1


def key_month(mk):
    return mk // 12, mk % 12 + 1


def month_label(mk):
    year, month = key_month(mk)
    return f"{MONTHS_SHORT[month - 1]}/{year}"


def root_of(document, kind, code):
    """Grupo de empresas do cliente: raiz do CNPJ (8 dígitos) ou o CPF; sem documento, o próprio código."""
    digits = "".join(ch for ch in str(dna._int(document) or "") if ch.isdigit())
    if not digits or int(digits) == 0:
        return f"C{code}"
    if (kind or "").strip().upper() == "F" or (not kind and len(digits) <= 11):
        return f"F{digits.zfill(11)}"
    return f"J{digits.zfill(14)[:8]}"


# ---------------------------------------------------------------------------
# Fatos
# ---------------------------------------------------------------------------

def build_facts(line_rows, customer_rows):
    """Linhas de nota no recorte do orçamento, somadas por mês e grupo de clientes, mais o cadastro dos grupos."""
    customers = {}
    for row in customer_rows:
        code = dna._int(row.get("cliente"))
        if code is None:
            continue
        first = dna._date(row.get("primeira"))
        city, uf = (row.get("cidade") or "").strip().title(), (row.get("uf") or "").strip()
        customers[code] = {
            "name": (row.get("nome") or "").strip() or f"Cliente {code}",
            "alias": (row.get("fantasia") or "").strip(),
            "place": f"{city}/{uf}" if city or uf else "",
            "root": root_of(row.get("documento"), row.get("tipo"), code),
            "first_mk": month_key(first.year, first.month) if first else None,
            "last": dna._date(row.get("ultima")).isoformat() if dna._date(row.get("ultima")) else None,
        }
    lines = []
    code_value = defaultdict(float)
    root_rep_value = defaultdict(float)
    for row in line_rows:
        day = dna._date(row.get("mes"))
        if day is None:
            continue
        family_desc = (row.get("familia") or "").strip()
        group = dna.product_group(family_desc, "++A" if dna._int(row.get("bi_laminado")) == 1 else "")
        unit, family = budget_panel.classify(row.get("empresa"), row.get("filial"), row.get("filial_producao"), family_desc, group,
                                             dna._int(row.get("serafina")) == 1)
        if family is None:
            continue
        code = dna._int(row.get("cliente"))
        info = customers.get(code)
        if info is None:
            info = customers[code] = {"name": f"Cliente {code}", "alias": "", "place": "", "root": f"C{code}", "first_mk": None, "last": None}
        mk = month_key(day.year, day.month)
        rep = dna.primary_rep(row.get("representante"))
        order = f"{dna._int(row.get('empresa'))}-{dna._int(row.get('filial'))}-{dna._int(row.get('pedido'))}"
        kg, gross, net = float(dna._num(row.get("peso"))), float(dna._num(row.get("bruto"))), float(dna._num(row.get("sem_impostos")))
        # O pedido das notas: valor e peso originais do item do pedido, rateados pela parte que a nota faturou.
        order_kg, order_gross, order_net = (float(dna._num(row.get("pedido_peso"))), float(dna._num(row.get("pedido_bruto"))),
                                            float(dna._num(row.get("pedido_sem_impostos"))))
        lines.append((mk, info["root"], code, rep, unit, family, order, kg, gross, net, order_kg, order_gross, order_net))
        code_value[code] += gross
        root_rep_value[(info["root"], rep)] += gross
    roots = {}
    for code, info in customers.items():
        root = roots.setdefault(info["root"], {"codes": [], "first_mk": None, "name": info["name"], "main": code, "rep": None, "place": info["place"]})
        root["codes"].append(code)
        if info["first_mk"] is not None and (root["first_mk"] is None or info["first_mk"] < root["first_mk"]):
            root["first_mk"] = info["first_mk"]
    for root in roots.values():
        main = max(root["codes"], key=lambda code: (code_value.get(code, 0.0), -code))
        root["main"] = main
        root["name"] = customers[main]["name"]
        root["place"] = customers[main]["place"]
        root["codes"].sort()
    for (root, rep), value in sorted(root_rep_value.items(), key=lambda item: item[1]):
        roots[root]["rep"] = rep
    months, active, buyers = _aggregate(lines)
    return {"lines": lines, "months": months, "active": active, "buyers": buyers, "roots": roots, "customers": customers}


def _empty_totals():
    """Totais de um mês: faturado (n com impostos, t sem impostos, k em kg), o pedido das mesmas notas (pn, pt, pk) e
    os pedidos faturados."""
    return {"n": 0.0, "t": 0.0, "k": 0.0, "pn": 0.0, "pt": 0.0, "pk": 0.0, "orders": set()}


def _aggregate(lines):
    """Totais de cada mês e de cada grupo de clientes no mês, e quem comprou em cada mês, a partir das linhas de nota."""
    months, active = {}, {}
    for mk, root, _code, _rep, _unit, _family, order, kg, gross, net, order_kg, order_gross, order_net in lines:
        for entry in (months.setdefault(mk, _empty_totals()), active.setdefault(root, {}).setdefault(mk, _empty_totals())):
            entry["n"] += gross
            entry["t"] += net
            entry["k"] += kg
            entry["pn"] += order_gross
            entry["pt"] += order_net
            entry["pk"] += order_kg
            entry["orders"].add(order)
    buyers = {}
    for root, by_month in active.items():
        for mk, entry in by_month.items():
            if entry["n"] > 0:
                buyers.setdefault(mk, set()).add(root)
    return months, active, buyers


def unit_facts(facts, unit):
    """Os fatos só com as notas de uma filial (unidade do orçamento), nos mesmos campos e com o cadastro dos grupos
    inteiro. Positivação, reativação e perdidos olham só as compras da filial; "novo" continua sendo a primeira
    compra do grupo na empresa e conta na filial de que ele comprou no mês."""
    lines = [line for line in facts["lines"] if line[4] == unit]
    months, active, buyers = _aggregate(lines)
    return {**facts, "lines": lines, "months": months, "active": active, "buyers": buyers, "unit": unit}


def load_facts(year, today, unit=None):
    """Fatos de jan do ano retrasado (menos a folga) até dez do ano (ou hoje), em cache por 10 minutos; com `unit`,
    só os da filial."""
    start_mk = month_key(year - 2, 1) - LOOKBACK
    start_year, start_month = key_month(start_mk)

    def load():
        end = datetime(year + 1, 1, 1)
        rows = dna._run({
            "lines": (LINES_SQL, {"inicio": datetime(start_year, start_month, 1), "fim": end}),
            "customers": (CUSTOMERS_SQL, {}),
        })
        facts = build_facts(rows["lines"], rows["customers"])
        facts["start_mk"] = start_mk
        facts["loaded_at"] = timezone.localtime().strftime("%H:%M:%S")
        return facts

    # "v2": as linhas ganharam o valor e o peso do pedido (o formato antigo não pode sair do cache).
    facts = panels.cached(f"committee-facts:v2:{year}:{today.isoformat()}", FACTS_SECONDS, load)
    if unit is None:
        return facts
    return panels.cached(f"committee-facts:v2:{year}:{today.isoformat()}:filial{unit}", FACTS_SECONDS, lambda: unit_facts(facts, unit))


def month_metrics(facts, mk):
    """Faturamento, peso, pedidos e os conjuntos de clientes (positivados, novos, reativados, perdidos) do mês."""
    # Mês sem nota no recorte vale zero (não "sem dado"): a janela de meses válidos é decidida por quem chama.
    month = facts["months"].get(mk) or _empty_totals()
    buyers = facts["buyers"]
    current = buyers.get(mk, set())
    before = [buyers.get(mk - step, set()) for step in (1, 2, 3)]
    recent = before[0] | before[1] | before[2]
    roots = facts["roots"]

    def bought_before(root):
        first = (roots.get(root) or {}).get("first_mk")
        if first is not None:
            return first < mk - 3
        return any(item < mk - 3 for item in facts["active"].get(root, {}))

    return {
        "n": month["n"], "t": month["t"], "k": month["k"], "orders": month["orders"],
        "pn": month.get("pn", 0.0), "pt": month.get("pt", 0.0), "pk": month.get("pk", 0.0),
        "buyers": current,
        "new": {root for root in current if (roots.get(root) or {}).get("first_mk") == mk},
        "react": {root for root in current if root not in recent and bought_before(root)},
        "lost": {root for root in buyers.get(mk - 3, set()) if root not in before[1] and root not in before[0] and root not in current},
    }


def indicator_values(metrics, basis):
    if metrics is None:
        return None
    value = metrics["n"] if basis != sales_budget.BASIS_NET else metrics["t"]
    orders = len(metrics["orders"])
    return {
        "faturamento": value,
        "peso": metrics["k"],
        "positivacao": len(metrics["buyers"]),
        "novos": len(metrics["new"]),
        "reativacao": len(metrics["react"]),
        "perdidos": len(metrics["lost"]),
        "pedidos": orders,
        "ticket": value / orders if orders else None,
        "preco": value / metrics["k"] if metrics["k"] else None,
        # Companheiros do faturamento e do peso (sem meta): o pedido das notas do mês.
        "pedido_valor": metrics.get("pt" if basis == sales_budget.BASIS_NET else "pn", 0.0),
        "pedido_peso": metrics.get("pk", 0.0),
    }


def year_values(facts, year, basis, today):
    """Valores dos 9 indicadores em cada mês do ano (None nos meses sem dado ou ainda por vir)."""
    last_mk = month_key(today.year, today.month)
    result = []
    for month in range(1, 13):
        mk = month_key(year, month)
        if mk > last_mk or mk < facts.get("start_mk", 0) + 3:
            result.append(None)
        else:
            result.append(indicator_values(month_metrics(facts, mk), basis))
    return result


# ---------------------------------------------------------------------------
# Metas e números digitados
# ---------------------------------------------------------------------------

def erp_goals(year, unit=None):
    """Metas de faturamento (R$) e peso (kg) por mês, da USU_TORCMET ou do orçamento (em cache por 10 minutos); com
    `unit`, só as da filial (a filial da meta é a unidade do orçamento)."""

    def load():
        goals = sales_budget.year_goals(year)
        value, weight = [None] * 12, [None] * 12
        for (company, branch, _family, month), entry in goals["units"].items():
            if company != 1 or not 1 <= month <= 12 or (unit is not None and branch != unit):
                continue
            value[month - 1] = (value[month - 1] or 0.0) + float(entry["value"])
            weight[month - 1] = (weight[month - 1] or 0.0) + float(entry["kg"])
        return {"faturamento": value, "peso": weight, "basis": goals["basis"], "sources": goals["sources"]}

    return panels.cached(f"committee-goals:{year}" + (f":filial{unit}" if unit is not None else ""), GOALS_SECONDS, load)


def typed_values(year, prefix):
    from .models import CommitteeValue

    result = defaultdict(lambda: [None] * 12)
    for item in CommitteeValue.objects.filter(year=year, key__startswith=prefix):
        if 1 <= item.month <= 12:
            result[item.key[len(prefix):]][item.month - 1] = float(item.value)
    return result


def manual_entries(year):
    """Tudo o que foi digitado no ano, por chave: {"values", "notes", "by", "at"}, cada um com os 12 meses."""
    from .models import CommitteeValue

    result = {}
    for item in CommitteeValue.objects.filter(year=year, month__gte=1, month__lte=12).select_related("updated_by"):
        entry = result.setdefault(item.key, {"values": [None] * 12, "notes": [""] * 12, "by": [""] * 12, "at": [""] * 12})
        index = item.month - 1
        entry["values"][index] = float(item.value)
        entry["notes"][index] = item.note
        entry["by"][index] = (item.updated_by.get_full_name() or item.updated_by.username) if item.updated_by else ""
        entry["at"][index] = timezone.localtime(item.updated_at).strftime("%d/%m/%Y %H:%M")
    return result


def goal_detail(year, unit=None):
    """Meta de cada indicador em cada mês (None = sem meta) e a origem de cada uma: "orcamento" (Metas de Vendas ou
    o orçamento do PBIX), "manual" (digitada) ou "calculada" (ticket e preço). Faturamento e peso usam o orçamento;
    a meta digitada só vale nos meses em que ele não tem meta. Numa filial só vale o orçamento dela: as metas
    digitadas são da empresa toda."""
    erp = erp_goals(year, unit)
    typed = typed_values(year, "meta.") if unit is None else {}
    goals, origin = {}, {}
    for key in ("faturamento", "peso"):
        manual = typed.get(key, [None] * 12)
        goals[key] = [budget if budget is not None else manual[index] for index, budget in enumerate(erp[key])]
        origin[key] = ["orcamento" if budget is not None else "manual" if manual[index] is not None else None for index, budget in enumerate(erp[key])]
    for key in TYPED_GOALS:
        goals[key] = list(typed.get(key, [None] * 12))
        origin[key] = ["manual" if value is not None else None for value in goals[key]]
    goals["ticket"] = [value / orders if value and orders else None for value, orders in zip(goals["faturamento"], goals["pedidos"])]
    goals["preco"] = [value / weight if value and weight else None for value, weight in zip(goals["faturamento"], goals["peso"])]
    for key in ("ticket", "preco"):
        origin[key] = ["calculada" if value is not None else None for value in goals[key]]
    return {"goals": goals, "origin": origin, "budget": {"faturamento": list(erp["faturamento"]), "peso": list(erp["peso"])},
            "basis": erp["basis"], "sources": erp["sources"]}


def goal_series(year):
    """Meta de cada indicador em cada mês (None = sem meta), a base do faturamento e as fontes do orçamento."""
    detail = goal_detail(year)
    return detail["goals"], detail["basis"], detail["sources"]


def manual_payload(year, detail, entries=None):
    """O que o botão "Preencher" mostra: as metas digitáveis (com os meses travados pelo orçamento) e os números
    da Revisão Semanal, com a observação, quem e quando."""
    entries = manual_entries(year) if entries is None else entries
    empty = {"values": [None] * 12, "notes": [""] * 12, "by": [""] * 12, "at": [""] * 12}
    goals = {}
    for key in MANUAL_GOALS:
        budget = detail["budget"].get(key)
        goals[key] = {
            # Peso: digita-se em kg (o painel mostra em toneladas).
            **entries.get(f"meta.{key}", empty), "label": "Peso (kg)" if key == "peso" else INDICATOR_BY_KEY[key]["label"], "unit": INDICATOR_BY_KEY[key]["unit"],
            "budget": budget, "locked": [value is not None for value in budget] if budget else [False] * 12,
        }
    weekly = {name: {**entries.get(key, empty), "label": WEEKLY_LABELS[name], "unit": "money"} for name, key in WEEKLY.items()}
    return {"goals": goals, "weekly": weekly}


def tolerance():
    from .models import CommitteeValue

    item = CommitteeValue.objects.filter(year=0, month=0, key=TOLERANCE_KEY).first()
    return float(item.value) if item else TOLERANCE_DEFAULT


def parse_number(text):
    """Número digitado ("1.234,5", "1234.5", "12%" é 12); vazio é None; inválido levanta ValueError."""
    raw = str(text if text is not None else "").strip().replace(" ", "")
    if raw == "":
        return None
    raw = raw.rstrip("%")
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", raw):
        raw = raw.replace(".", "")  # "1.234" é milhar, como se escreve aqui
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"Valor inválido: {text}") from exc
    if not value.is_finite():
        raise ValueError(f"Valor inválido: {text}")
    return value


# ---------------------------------------------------------------------------
# Status e acumulado (as fórmulas da planilha)
# ---------------------------------------------------------------------------

def status_of(real, goal, direction, limit, running=False):
    if real is None:
        return "sem_dado"
    if running:
        return "andamento"
    if not goal:
        return "sem_meta"
    # Arredondado: 95 contra 100 é -5% (a tolerância inclusive), não -5,0000000000000044% do ponto flutuante.
    gap = round(real / goal - 1, 9)
    if direction == "down":
        return "no_alvo" if gap <= 0 else "atencao" if gap <= limit else "abaixo"
    return "no_alvo" if gap >= 0 else "atencao" if gap >= -limit else "abaixo"


def change(value, base):
    return value / base - 1 if value is not None and base else None


def accumulate(indicator, series_by_key, months):
    """Acumulado de jan até `months` de uma série por indicador ({chave: [12 valores]})."""
    if indicator["acc"] == "ratio":
        top, bottom = indicator["ratio"]
        numerator = accumulate(INDICATOR_BY_KEY[top], series_by_key, months)
        denominator = accumulate(INDICATOR_BY_KEY[bottom], series_by_key, months)
        return numerator / denominator if numerator is not None and denominator else None
    window = series_by_key[indicator["key"]][:months]
    if not window or any(value is None for value in window):
        return None
    total = sum(window)
    return total / len(window) if indicator["acc"] == "avg" else total


def by_key(values):
    """[12 dicts de indicadores] → {indicador: [12 valores]}."""
    return {item["key"]: [entry[item["key"]] if entry else None for entry in values] for item in INDICATORS}


def order_by_key(values):
    """[12 dicts de indicadores] → {faturamento|peso: [12 valores do pedido das notas]}."""
    return {key: [entry.get(companion) if entry else None for entry in values] for key, companion in ORDER_COMPANIONS.items()}


def order_row(series, month, frozen=None):
    """O pedido ao lado do faturamento (ou do peso) na linha do indicador: o mês, o ano anterior e o acumulado.
    `series` = {offset: [12 valores]} (os meses fechados já com o valor da foto); `frozen` = o pedido na foto do
    fechamento do mês, que fixa o ano anterior como no indicador."""
    indicator = {"acc": "sum", "key": "x"}
    real, previous = series[0][month - 1], series[1][month - 1]
    if frozen and "previous" in frozen:
        previous = frozen["previous"]
    acc_real, acc_previous = accumulate(indicator, {"x": series[0]}, month), accumulate(indicator, {"x": series[1]}, month)
    return {
        "real": real, "previous": previous, "vs_previous": change(real, previous),
        "acc_real": acc_real, "acc_previous": acc_previous, "acc_vs_previous": change(acc_real, acc_previous),
        "series": {"real": series[0], "previous": series[1], "previous2": series[2]},
    }


# ---------------------------------------------------------------------------
# Fechamento do mês: depois de fechado, nada do mês muda (permanente)
# ---------------------------------------------------------------------------

# A foto guarda a linha de cada indicador como a tela mostrava no fechamento (no faturamento e no peso, também o
# pedido das notas; as fotos de antes disso não o têm, e o pedido desses meses vem do ERP).
CLOSE_FIELDS = ("real", "goal", "previous", "acc_real", "acc_goal", "acc_previous", "status")
ORDER_CLOSE_FIELDS = ("real", "previous", "acc_real", "acc_previous")


def closed_months(year):
    """Meses fechados do ano: {mês: CommitteeMonthClose}."""
    from .models import CommitteeMonthClose

    return {item.month: item for item in CommitteeMonthClose.objects.filter(year=year).select_related("closed_by")}


def close_of(year, month):
    from .models import CommitteeMonthClose

    return CommitteeMonthClose.objects.filter(year=year, month=month).select_related("closed_by").first()


def close_json(item):
    """O fechamento no formato das telas: o mês, quem fechou, quando e a hora dos dados do ERP da foto."""
    if item is None:
        return None
    return {
        "year": item.year, "month": item.month, "label": f"{MONTH_NAMES[item.month - 1]} de {item.year}",
        "by": (item.closed_by.get_full_name() or item.closed_by.username) if item.closed_by else "",
        "at": timezone.localtime(item.closed_at).strftime("%d/%m/%Y %H:%M"),
        "data_at": (item.snapshot or {}).get("loaded_at", ""),
    }


def closed_message(item):
    info = close_json(item)
    who = f", por {info['by']}" if info["by"] else ""
    return f"{info['label'].capitalize()} está fechado desde {info['at']}{who}: o mês não aceita mais alterações."


def _close_rows(data):
    rows = {}
    for row in data["rows"]:
        rows[row["key"]] = {field: row[field] for field in CLOSE_FIELDS}
        if row.get("order"):
            rows[row["key"]]["order"] = {field: row["order"][field] for field in ORDER_CLOSE_FIELDS}
    return rows


def close_snapshot(data, units=None):
    """Foto do mês no fechamento (de panel_data): os números dos 9 indicadores, a tolerância e a base. Com `units`
    ({filial: panel_data da filial}), também a foto de cada filial, para o filtro de filial."""
    snapshot = {"rows": _close_rows(data), "tolerance": data["tolerance"], "basis": data["basis"], "loaded_at": data.get("loaded_at", "")}
    if units:
        snapshot["units"] = {str(unit): {"rows": _close_rows(unit_data)} for unit, unit_data in units.items()}
    return snapshot


def close_rows(item, unit=None):
    """Os indicadores da foto do fechamento: da empresa toda ou de uma filial ({} se a foto não tem a filial)."""
    snapshot = (item.snapshot or {}) if item is not None else {}
    if unit is None:
        return snapshot.get("rows") or {}
    return ((snapshot.get("units") or {}).get(str(unit)) or {}).get("rows") or {}


def close_check(data, today):
    """Pode fechar o mês de `data` (panel_data)? Só mês que já terminou, ainda aberto e com todas as justificativas
    obrigatórias (depois do fechamento não dá mais para escrevê-las)."""
    year, month = data["year"], data["month"]
    missing = [{"key": row["key"], "tab": row["tab"], "status_label": row["status_label"]}
               for row in data["rows"] if row["note_required"] and not row["note"]["text"]]
    label = data["month_label"]
    if data.get("closed"):
        reason = f"{label.capitalize()} já está fechado."
    elif month_key(year, month) >= month_key(today.year, today.month):
        reason = f"{label.capitalize()} ainda não terminou: só se fecha um mês que já acabou."
    elif missing:
        reason = (f"Falta a justificativa obrigatória em {', '.join(item['tab'] for item in missing)}. "
                  "Preencha antes de fechar: depois do fechamento não dá mais para escrever.")
    else:
        reason = ""
    return {"can_close": not reason, "reason": reason, "missing": missing}


# ---------------------------------------------------------------------------
# Painel
# ---------------------------------------------------------------------------

def default_month(year, today):
    """Mês de análise: o último mês fechado (no ano corrente); dezembro nos anos que já passaram."""
    if year < today.year:
        return 12
    if year > today.year:
        return 1
    return max(today.month - 1, 1)


def note_json(note):
    """Justificativa no formato das telas: texto, ação ligada, quem e quando."""
    return {
        "text": note.text if note else "",
        "action": note.action_number if note else None,
        "by": (note.updated_by.get_full_name() or note.updated_by.username) if note and note.updated_by else "",
        "at": timezone.localtime(note.updated_at).strftime("%d/%m/%Y %H:%M") if note else "",
    }


def action_brief(item, today):
    """Ação no formato do painel: o bastante para listar e para editar junto da justificativa."""
    from .models import CommitteeAction

    return {
        "number": item.number, "subject": item.subject, "status": item.status, "status_label": item.get_status_display(),
        "kind": item.kind, "kind_label": item.get_kind_display(), "responsible": item.responsible, "board": item.get_board_display(),
        "board_key": item.board, "origin": item.origin, "indicator": item.indicator, "committee_date": item.committee_date.isoformat(),
        "deadline": item.deadline.isoformat(), "description": item.description, "result": item.result,
        "open": item.status not in CommitteeAction.CLOSED, "overdue": item.status not in CommitteeAction.CLOSED and item.deadline < today,
    }


def panel_data(year, month, today, unit=None):
    """O Painel do mês: os 9 indicadores (real, meta, anos anteriores, acumulado e status), as justificativas, as
    ações e os números digitados. Com `unit`, os números da filial contra a meta do orçamento dela, sem as
    justificativas (são do total da empresa)."""
    from .models import CommitteeAction, CommitteeNote

    facts = load_facts(year, today, unit)
    detail = goal_detail(year, unit)
    goals, basis, sources = detail["goals"], detail["basis"], detail["sources"]
    limit = tolerance()
    raw = {offset: year_values(facts, year - offset, basis, today) for offset in (0, 1, 2)}
    values = {offset: by_key(raw[offset]) for offset in (0, 1, 2)}
    orders = {offset: order_by_key(raw[offset]) for offset in (0, 1, 2)}
    # Meses fechados: o real (e, no ano, a meta) de cada um é o da foto do fechamento em todas as séries; assim o
    # gráfico, a aba Dados e o acumulado não mudam quando o ERP ou o orçamento mudam depois. O pedido também, quando
    # a foto o tem.
    closes = {offset: closed_months(year - offset) for offset in (0, 1, 2)}
    for offset, items in closes.items():
        for closed_month, item in items.items():
            for key, frozen in close_rows(item, unit).items():
                if key not in INDICATOR_BY_KEY:
                    continue
                values[offset][key][closed_month - 1] = frozen.get("real")
                if key in orders[offset] and "real" in (frozen.get("order") or {}):
                    orders[offset][key][closed_month - 1] = frozen["order"]["real"]
                if offset == 0:
                    goals[key][closed_month - 1] = frozen.get("goal")
    closed = closes[0].get(month)
    frozen_rows = close_rows(closed, unit) if closed else {}
    running = month_key(year, month) == month_key(today.year, today.month)
    # As justificativas (do indicador e dos agrupamentos) são do total da empresa: a visão da filial não as mostra.
    month_notes = list(CommitteeNote.objects.filter(year=year, month=month).select_related("updated_by")) if unit is None else []
    # Justificativa do indicador inteiro; as dos agrupamentos ("O que explica o mês") vão à parte, em group_notes.
    notes = {note.indicator: note for note in month_notes if not note.dimension}
    rows = []
    for indicator in INDICATORS:
        key = indicator["key"]
        real = values[0][key][month - 1]
        goal = goals[key][month - 1]
        previous = values[1][key][month - 1]
        acc_real = accumulate(indicator, values[0], month)
        acc_goal = accumulate(indicator, goals, month)
        acc_previous = accumulate(indicator, values[1], month)
        status = status_of(real, goal, indicator["dir"], limit, running)
        frozen = frozen_rows.get(key)
        if frozen:
            # Mês fechado: o ano anterior e o status ficam os do fechamento (mesmo que a tolerância mude depois).
            previous = frozen.get("previous")
            if frozen.get("status") in STATUS_LABELS:
                status = frozen["status"]
        note = notes.get(key)
        rows.append({
            **{field: indicator[field] for field in ("key", "tab", "label", "unit", "dir", "definition", "source")},
            "typed_goal": key in TYPED_GOALS, "manual_goal": key in MANUAL_GOALS, "goal_origin": detail["origin"][key],
            "real": real, "goal": goal, "rm": change(real, goal), "previous": previous, "vs_previous": change(real, previous),
            "acc_real": acc_real, "acc_goal": acc_goal, "acc_rm": change(acc_real, acc_goal),
            "acc_previous": acc_previous, "acc_vs_previous": change(acc_real, acc_previous),
            "status": status, "status_label": STATUS_LABELS[status], "note_required": unit is None and note_required(status),
            "series": {"real": values[0][key], "previous": values[1][key], "previous2": values[2][key], "goal": goals[key]},
            "note": note_json(note),
            "order": order_row({offset: orders[offset][key] for offset in (0, 1, 2)}, month, (frozen or {}).get("order"))
            if key in ORDER_COMPANIONS else None,
        })
    open_actions = CommitteeAction.objects.exclude(status__in=CommitteeAction.CLOSED)
    action_items = list(CommitteeAction.objects.order_by("-number")[:300])
    # As ações ligadas às justificativas do mês entram mesmo que sejam antigas (a tela edita a ação junto).
    linked = {note.action_number for note in month_notes if note.action_number} - {item.number for item in action_items}
    if linked:
        action_items += list(CommitteeAction.objects.filter(number__in=linked))
    actions = [action_brief(item, today) for item in action_items]
    group_notes = [{"indicator": note.indicator, "dimension": note.dimension, "item": note.item, "item_label": note.item_label, **note_json(note)}
                   for note in month_notes if note.dimension]
    return {
        "year": year, "month": month, "month_label": f"{MONTH_NAMES[month - 1]} de {year}", "running": running, "branch": branch_json(unit),
        "today": today.isoformat(), "tolerance": limit, "basis": basis, "basis_label": sales_budget.BASIS_LABELS.get(basis, basis),
        "sources": sources, "rows": rows, "months": MONTHS_SHORT, "loaded_at": facts.get("loaded_at", ""),
        "actions": actions, "group_notes": group_notes, "manual": manual_payload(year, detail),
        "closed": close_json(closed), "closed_months": sorted(closes[0]),
        "counters": {
            "decisions_open": open_actions.filter(kind=CommitteeAction.KIND_DECISION).count(),
            "overdue": open_actions.filter(deadline__lt=today).count(),
            "open": open_actions.count(),
        },
    }


def month_status(year, month, today):
    """Status de cada indicador no mês, sem montar o painel inteiro: valida a justificativa obrigatória."""
    facts = load_facts(year, today)
    detail = goal_detail(year)
    values = by_key(year_values(facts, year, detail["basis"], today))
    running = month_key(year, month) == month_key(today.year, today.month)
    limit = tolerance()
    return {item["key"]: status_of(values[item["key"]][month - 1], detail["goals"][item["key"]][month - 1], item["dir"], limit, running)
            for item in INDICATORS}


def current_month_summary(today, unit=None):
    """Parte de baixo do Painel: projeção do mês corrente contra a meta, pedidos em risco e oportunidades. Os dois
    últimos não existem no ERP: vêm da Revisão Semanal, digitados no botão "Preencher" (sem o valor digitado, os
    pedidos em risco são os pedidos em atraso). Com `unit`, só a filial: faturado, carteira, atrasos e a meta dela;
    a Revisão Semanal é da empresa toda e fica de fora."""
    from .models import CommitteeValue

    def mine(fact):
        return unit is None or fact.get("u") == unit

    data = budget_panel.budget_payload(today.year, today)
    current_mk = month_key(today.year, today.month)
    net = data["basis"] == sales_budget.BASIS_NET
    billing = [fact for fact in data["billing"] if fact["m"] == today.month and mine(fact)]
    billed_value = sum((fact["t"] if net else fact["n"]) or 0 for fact in billing)
    billed_kg = sum(fact["k"] or 0 for fact in billing)
    # O pedido das notas do mês (valor e peso originais), dos fatos do comitê: o mesmo recorte do faturado.
    billed_orders = month_metrics(load_facts(today.year, today, unit), current_mk)
    open_value = open_kg = late_value = late_kg = 0.0
    late_orders = set()
    for fact in data["orders"]:
        if not mine(fact):
            continue
        mk = fact.get("mk")
        in_year_late = fact.get("late") and mk is not None and mk // 12 == today.year
        if mk == current_mk or in_year_late or mk is None:
            open_value += fact.get("v") or 0
            open_kg += fact.get("k") or 0
        if fact.get("late"):
            late_value += fact.get("v") or 0
            late_kg += fact.get("k") or 0
            late_orders.add(fact.get("o"))
    goal_value = sum(goal["v"] or 0 for goal in data["goals"]["units"] if goal["m"] == today.month and mine(goal))
    goal_kg = sum(goal["k"] or 0 for goal in data["goals"]["units"] if goal["m"] == today.month and mine(goal))
    business = next((item for item in data["business"] if item["m"] == today.month), {"total": 0, "elapsed": 0})
    typed = {} if unit is not None else {item.key: item for item in CommitteeValue.objects.filter(
        year=today.year, month=today.month, key__in=[OPPORTUNITIES_KEY, RISK_KEY, "meta.faturamento", "meta.peso"])}
    opportunities, risk = typed.get(OPPORTUNITIES_KEY), typed.get(RISK_KEY)
    goal_manual = False
    if not goal_value and typed.get("meta.faturamento"):
        # Mês sem meta no orçamento: vale a meta digitada.
        goal_value, goal_manual = float(typed["meta.faturamento"].value), True
        goal_kg = float(typed["meta.peso"].value) if typed.get("meta.peso") else goal_kg
    return {
        "year": today.year, "month": today.month,
        "month_label": f"{MONTH_NAMES[today.month - 1]} de {today.year}",
        "billed_value": billed_value, "billed_kg": billed_kg,
        "billed_order_value": billed_orders["pt" if net else "pn"], "billed_order_kg": billed_orders["pk"],
        "projection_value": billed_value + open_value, "projection_kg": billed_kg + open_kg,
        "goal_value": goal_value or None, "goal_kg": goal_kg or None,
        "projection_ratio": (billed_value + open_value) / goal_value if goal_value else None,
        "pace": business["elapsed"] / business["total"] if business.get("total") else None,
        "late_value": late_value, "late_kg": late_kg, "late_orders": len(late_orders),
        "opportunities": float(opportunities.value) if opportunities else None,
        "opportunities_note": opportunities.note if opportunities else "",
        "risk_value": float(risk.value) if risk else None, "risk_note": risk.note if risk else "",
        "goal_manual": goal_manual, "branch": branch_json(unit),
        "basis_label": sales_budget.BASIS_LABELS.get(data["basis"], data["basis"]),
    }


# ---------------------------------------------------------------------------
# Roteiro do comitê (a aba "Leia-me" da planilha), com a situação do mês em cada bloco
# ---------------------------------------------------------------------------

RITUAL_RULES = [
    ("Pré-comitê constrói, comitê decide", "Na reunião com a Diretoria, números, justificativas e planos chegam prontos do pré-comitê."),
    ("Operação fica na semanal", "Oportunidades, cotações, carteira e preços são tratados na Revisão Semanal. Aqui só entra o que ela não conseguiu resolver."),
    ("Nada sai sem dono", "Toda ação ou decisão tem responsável, prazo e status na lista de Ações e decisões."),
]
RITUAL_FILL = [
    ("Real do mês", "Automático: vem do ERP assim que o mês fecha. Nada a digitar."),
    ("Metas", "Faturamento e peso vêm do orçamento do ano (Metas de Vendas). As dos outros indicadores, em \"Metas e dados\"."),
    ("Justificativa e ação", "Na aba de cada indicador (e em cada linha de \"O que explica o mês\"), pelo supervisor, no pré-comitê (fato e número); "
                            "a ação vai no mesmo formulário e ganha o número sozinha. Obrigatória no que está abaixo da meta "
                            "(\"Abaixo\" ou \"Atenção\"); opcional no que está no alvo, para registrar o que explica o bom resultado."),
    ("Ações e decisões", "Na tela Ações e decisões: numeração automática, responsável, diretoria, prazo e status."),
    ("Cores", "Verde = no alvo · amarelo = atenção (até a tolerância) · vermelho = abaixo · cinza = sem meta."),
]


def _plural(count, one, many):
    return f"{count} {one if count == 1 else many}"


def weekly_check(current):
    """Item "Oportunidades e pedidos em risco" do roteiro: não há fonte no ERP; diz se o mês corrente já foi preenchido."""
    item = {"title": "Oportunidades e pedidos em risco", "sheet": "Painel: \"← da Revisão Semanal\".", "target": "aba:painel"}
    if not current:
        return {**item, "now": "Sem fonte no ERP: preencher no botão \"Preencher\" do mês corrente, no Painel, ou em \"Metas e dados\".", "tone": "warn"}
    filled = [label for label, value in (("oportunidades", current.get("opportunities")), ("pedidos em risco", current.get("risk_value"))) if value is not None]
    missing = [label for label in ("oportunidades", "pedidos em risco") if label not in filled]
    if not missing:
        return {**item, "now": f"Preenchidos para {current['month_label']} (Revisão Semanal).", "tone": "good"}
    text = f"Sem fonte no ERP. {current['month_label'].capitalize()}: falta preencher {' e '.join(missing)} no botão \"Preencher\" do mês corrente."
    if "pedidos em risco" in missing:
        text += " Até lá, os pedidos em risco são os pedidos em atraso do ERP."
    return {**item, "now": text, "tone": "warn"}


def ritual(data, current=None):
    """Os dois momentos do comitê (pré-comitê e comitê com a Diretoria), as regras e o que validar, com a
    situação do mês: o que está fora do alvo, sem justificativa, sem ação ou vencido. `current` é o mês
    corrente (current_month_summary), para dizer se os números da Revisão Semanal foram preenchidos.
    Alvos: "aba:<chave>" (aba desta tela) ou "pagina:<acoes|metas>"."""
    rows = data["rows"]
    counters = data["counters"]
    running = data["running"]
    out = [row for row in rows if row["status"] in ("abaixo", "atencao")]
    below = [row for row in rows if row["status"] == "abaixo"]
    without_note = [row for row in out if not row["note"]["text"]]
    without_action = [row for row in below if not row["note"]["action"]]
    first_out = f"aba:{out[0]['key']}" if out else "aba:faturamento"
    counts = {status: sum(1 for row in rows if row["status"] == status) for status in STATUS_LABELS}
    overdue = {"tone": "bad" if counters["overdue"] else "good",
               "text": f"{_plural(counters['overdue'], 'vencida', 'vencidas')} · {_plural(counters['open'], 'em aberto', 'em aberto')}"}
    decisions = {"tone": "info" if counters["decisions_open"] else "good",
                 "text": _plural(counters["decisions_open"], "decisão em aberto", "decisões em aberto")}
    closed = data.get("closed")
    if closed:
        closing_status = {"tone": "good", "text": f"mês fechado em {closed['at']}" + (f" por {closed['by']}" if closed["by"] else "")}
    elif running:
        closing_status = {"tone": "info", "text": "mês em andamento: fecha depois que terminar"}
    else:
        missing = len(without_note)
        closing_status = {"tone": "warn", "text": "mês aberto: fechar depois da ata"
                          + (f" (falta{'m' if missing > 1 else ''} {missing} justificativa{'s' if missing > 1 else ''} obrigatória{'s' if missing > 1 else ''})"
                             if missing else "")}
    if running:
        month_status = {"tone": "info", "text": "mês em andamento: sem status"}
        notes_status = plans_status = deviations = month_status
    else:
        month_status = {"tone": "bad" if counts["abaixo"] else "warn" if counts["atencao"] else "good",
                        "text": f"{counts['no_alvo']} no alvo · {counts['atencao']} em atenção · {counts['abaixo']} abaixo · {counts['sem_meta']} sem meta"}
        notes_status = {"tone": "warn" if without_note else "good",
                        "text": f"{len(out)} abaixo da meta · {_plural(len(without_note), 'sem a justificativa obrigatória', 'sem a justificativa obrigatória')}"}
        plans_status = {"tone": "bad" if without_action else "good",
                        "text": _plural(len(without_action), 'indicador "Abaixo" sem ação', 'indicadores "Abaixo" sem ação')}
        deviations = {"tone": "warn" if out else "good", "text": ", ".join(row["tab"] for row in out) or "nenhum indicador fora do alvo"}
    moments = [
        {"title": "Momento 1 · Pré-comitê com os supervisores", "when": "até 2 dias antes", "blocks": [
            {"title": "Ações anteriores", "minutes": 10, "where": "Ações e decisões: o que venceu ou ficou parado.", "target": "pagina:acoes", "status": overdue},
            {"title": "Indicador por indicador", "minutes": 50, "where": "Abas de cada indicador (gráfico + tabela): o supervisor apresenta e escreve a justificativa "
             "(obrigatória no que está abaixo da meta, opcional no que está no alvo) e registra a ação no mesmo formulário, na própria aba.",
             "target": first_out, "status": notes_status},
            {"title": "Planos de ação", "minutes": 20, "where": "Ações e decisões, tipo \"Plano de ação\": um para cada indicador \"Abaixo\", com responsável e prazo.",
             "target": "pagina:acoes", "status": plans_status},
            {"title": "O que sobe à Diretoria", "minutes": 10, "where": "O que o time não resolve sozinho vira \"Decisão da Diretoria\". Junta-se ao que veio da Revisão Semanal.",
             "target": "pagina:acoes", "status": decisions},
        ]},
        {"title": "Momento 2 · Comitê com a Diretoria", "when": "no dia do comitê", "blocks": [
            {"title": "Ações e decisões anteriores", "minutes": 10, "where": "Ações e decisões: o que a Diretoria decidiu da última vez saiu do papel?", "target": "pagina:acoes", "status": overdue},
            {"title": "Resultado do mês", "minutes": 15, "where": "Painel: os 9 indicadores numa tela, com a justificativa que veio do pré-comitê. Abrir a aba do indicador só se precisar.",
             "target": "aba:painel", "status": month_status},
            {"title": "Desvios e planos", "minutes": 20, "where": "Só indicadores \"Abaixo\" ou \"Atenção\": justificativa e plano já prontos. A Diretoria valida ou muda.",
             "target": first_out, "status": deviations},
            {"title": "Mês corrente", "minutes": 5, "where": "Painel, parte de baixo: projeção do mês, pedidos em risco e oportunidades da Revisão Semanal. Só leitura.",
             "target": "aba:painel", "status": None},
            {"title": "Decisões estratégicas", "minutes": 30, "where": "Ações e decisões, tipo \"Decisão da Diretoria\" em aberto: cada uma sai com diretoria, responsável e prazo.",
             "target": "pagina:acoes", "status": decisions},
            {"title": "Fechamento", "minutes": 10, "where": "Reler as decisões do dia. Ata em até 24 h: a tela \"Ata do comitê\" monta e imprime. "
             "Com tudo justificado, \"Fechar o mês\" trava o mês para sempre.",
             "target": "pagina:ata", "status": closing_status},
        ]},
    ]
    for moment in moments:
        moment["minutes"] = sum(block["minutes"] for block in moment["blocks"])
        for number, block in enumerate(moment["blocks"], start=1):
            block["number"] = number
    typed = [row for row in rows if row["key"] in TYPED_GOALS]
    with_goal = [row for row in typed if any(value is not None for value in row["series"]["goal"])]
    checks = [
        {"title": "Real 2026", "sheet": "O arquivo de origem só tem jan e fev/2026. Faltam mar a out.",
         "now": "O real de todos os meses vem do ERP.", "tone": "good"},
        {"title": "Metas", "sheet": "Só faturamento e peso têm meta. Sem meta, o indicador aparece como \"Sem meta\" e não tem status.",
         "now": f"Faturamento e peso vêm do orçamento (iguais aos da planilha, mês a mês). Outros indicadores: {len(with_goal)} de {len(typed)} com meta digitada "
                f"(botão \"Preencher\" na coluna Meta do Painel, na aba do indicador ou em \"Metas e dados\").",
         "tone": "good" if len(with_goal) == len(typed) else "warn", "target": "pagina:metas"},
        {"title": "Faturamento", "sheet": "Definir a base: com ou sem IPI, com ou sem bonificação. Vale também para 2024 e 2025.",
         "now": "O ConnectMX usa o valor sem IPI e sem bonificação, o que bate com a planilha (0,4% de diferença média). Falta confirmar.", "tone": "warn"},
        {"title": "Peso", "sheet": "Os números de origem estão em kg, embora a aba dissesse toneladas. Confirmar.",
         "now": "O ERP grava kg; o painel mostra em toneladas.", "tone": "good"},
        {"title": "Sem dado ainda", "sheet": "Reativação nunca foi medida. Top 100 clientes fica para a próxima versão.",
         "now": "A reativação é calculada do ERP e o Top 100 clientes tem tela própria.", "tone": "good"},
        {"title": "Clientes perdidos e novos", "sheet": "",
         "now": "As regras não reproduzem a série da planilha (perdidos: ~40 por mês contra 8 a 27). Falta validar.", "tone": "warn", "target": "pagina:metas"},
        weekly_check(current),
    ]
    return {"moments": moments, "rules": RITUAL_RULES, "fill": RITUAL_FILL, "checks": checks,
            "pending": sum(1 for check in checks if check["tone"] != "good")}


# ---------------------------------------------------------------------------
# Ata do comitê ("Fechamento: reler as decisões do dia. Ata em até 24 h.")
# ---------------------------------------------------------------------------

def _br(value, digits=0):
    text = f"{value:,.{digits}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_value(unit, value):
    """Número da ata como no painel: R$ inteiro, toneladas, R$/kg, % com sinal ou quantidade."""
    if value is None:
        return "–"
    if unit == "pct":
        return f"{'+' if value > 0 else ''}{_br(value * 100, 1)}%"
    if unit == "money":
        return f"R$ {_br(value)}"
    if unit == "kg":
        return f"{_br(value / 1000)} t"
    if unit == "price":
        return f"R$ {_br(value, 2)}/kg"
    return _br(value) if float(value).is_integer() else _br(value, 1)


def _br_date(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else "–"


STATUS_TONES = {"no_alvo": "good", "atencao": "warn", "abaixo": "bad", "sem_meta": "info", "sem_dado": "muted", "andamento": "info"}


def minutes(data, meeting, actions, current=None):
    """Conteúdo da ata: o resultado do mês (com justificativas e ações), os desvios com o plano de cada um, as ações
    e decisões abertas na reunião de `meeting`, as pendências de comitês anteriores e o mês corrente.
    `actions`: as ações no formato da tela de Ações e decisões (committee_views._action_json)."""
    def dated(item):
        return {**item, "deadline_br": _br_date(item["deadline"]), "committee_br": _br_date(item["committee_date"])}

    actions = [dated(item) for item in actions]
    by_number = {item["number"]: item for item in actions}
    rows = []
    for row in data["rows"]:
        action = by_number.get(row["note"]["action"]) if row["note"]["action"] else None
        rows.append({
            "key": row["key"], "label": row["label"], "status": row["status"], "status_label": row["status_label"],
            "tone": STATUS_TONES.get(row["status"], "info"),
            "real": fmt_value(row["unit"], row["real"]), "goal": fmt_value(row["unit"], row["goal"]), "rm": fmt_value("pct", row["rm"]),
            "acc_real": fmt_value(row["unit"], row["acc_real"]), "acc_rm": fmt_value("pct", row["acc_rm"]),
            "vs_previous": fmt_value("pct", row["vs_previous"]), "note": row["note"]["text"], "note_by": row["note"]["by"],
            "action_number": row["note"]["action"], "action": action,
            # Faturamento e peso: o pedido das notas do mês numa linha logo abaixo.
            "order": {
                "label": ORDER_LABELS[row["key"]], "real": fmt_value(row["unit"], row["order"]["real"]), "acc_real": fmt_value(row["unit"], row["order"]["acc_real"]),
                "vs": fmt_value("pct", change(row["real"], row["order"]["real"])), "acc_vs": fmt_value("pct", change(row["acc_real"], row["order"]["acc_real"])),
            } if row.get("order") else None,
        })
    deviations = [row for row in rows if row["status"] in NOTE_REQUIRED]
    iso = meeting.isoformat()
    decided = [item for item in actions if item["committee_date"] == iso]
    pending = [item for item in actions if item["committee_date"] < iso and item["status"] not in ("concluido", "cancelado")]
    counts = {status: sum(1 for row in rows if row["status"] == status) for status in STATUS_LABELS}
    summary = None
    if current:
        risk_typed = current.get("risk_value") is not None
        summary = [
            ("Projeção do mês corrente", fmt_value("money", current.get("projection_value")),
             f"{fmt_value('pct', current['projection_ratio'] - 1)} contra a meta de {fmt_value('money', current.get('goal_value'))}"
             if current.get("projection_ratio") is not None else "sem meta no mês"),
            ("Pedidos em risco", fmt_value("money", current["risk_value"] if risk_typed else current.get("late_value")),
             (current.get("risk_note") or "Revisão Semanal") if risk_typed else "pedidos em atraso do ERP (sem o valor da Revisão Semanal)"),
            ("Oportunidades abertas (ponderado)", fmt_value("money", current.get("opportunities")),
             current.get("opportunities_note") or ("Revisão Semanal" if current.get("opportunities") is not None else "não informado")),
        ]
    return {
        "meeting": meeting, "month_label": data["month_label"], "running": data["running"], "rows": rows, "deviations": deviations,
        "closed": data.get("closed"),
        # Justificativas obrigatórias que faltam e os destaques (no alvo, com justificativa).
        "missing_notes": [row for row in deviations if not row["note"]],
        # Justificativas e ações de cada agrupamento (família, representante, unidade ou cliente), na ordem dos indicadores.
        "group_notes": [
            {"indicator_label": INDICATOR_BY_KEY[note["indicator"]]["label"],
             "dimension_label": COMPOSITION_DIMS.get(note["dimension"], "").replace("Por ", "").capitalize(),
             "item_label": note["item_label"] or note["item"], "text": note["text"], "by": note["by"],
             "action": by_number.get(note["action"]) if note["action"] else None}
            for note in sorted(data.get("group_notes", []), key=lambda note: (INDICATOR_KEYS.index(note["indicator"]) if note["indicator"] in INDICATOR_KEYS else 99,
                                                                                note["dimension"], note["item_label"]))
            if note["indicator"] in INDICATOR_BY_KEY and (note["text"] or note["action"])
        ],
        "highlights": [row for row in rows if row["status"] == "no_alvo" and row["note"]],
        "decided": decided, "decisions": [item for item in decided if item["kind"] == "decisao"],
        "plans": [item for item in decided if item["kind"] != "decisao"], "pending": pending,
        "overdue": [item for item in pending if item["overdue"]], "counts": counts, "current": summary,
        "current_label": current.get("month_label") if current else "",
    }


# ---------------------------------------------------------------------------
# "Expandir dados" (resultados no formato do MXDrill)
# ---------------------------------------------------------------------------

def _money(value):
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if value is not None else "–"


def _kg(value):
    return f"{value:,.0f} kg".replace(",", ".") if value is not None else "–"


def _int_text(value):
    return f"{value:,.0f}".replace(",", ".") if value is not None else "–"


def _period_text(year, months):
    if len(months) == 1:
        return f"{MONTH_NAMES[months[0] - 1]} de {year}"
    return f"{MONTHS_SHORT[months[0] - 1]} a {MONTHS_SHORT[months[-1] - 1]} de {year}"


def _value_of(totals, net):
    return totals[1] if net else totals[0]


def _rep_name(names, rep):
    return names["reps"].get(rep) or (f"Representante {rep}" if rep else "Sem representante")


def _root_row(facts, root, profile_url, names):
    info = facts["roots"].get(root) or {"name": root, "codes": [], "main": None, "rep": None, "place": ""}
    codes = info["codes"]
    return {
        "customer": info["name"],
        "href": profile_url(info["main"]) if info.get("main") and profile_url else None,
        "sub": " · ".join(part for part in (f"{len(codes)} códigos" if len(codes) > 1 else (str(codes[0]) if codes else ""), info.get("place") or "") if part),
        "rep": _rep_name(names, info.get("rep")),
    }


_FAMILY_GROUPS = {}


def family_label(code):
    """Rótulo da família da meta: os grupos de produto que caem nela e o código (ex.: "Bobina Mono Impresso (800007)")."""
    if not _FAMILY_GROUPS:
        _FAMILY_GROUPS.update({family: sorted(group.title() for group in groups) for family, groups in budget_panel._mapped_groups().items()})
    groups = _FAMILY_GROUPS.get(str(code))
    return f"{' + '.join(groups)} ({code})" if groups else str(code)


def _root_totals(facts, root, mks):
    entry = facts["active"].get(root, {})
    gross = sum(entry.get(mk, {}).get("n", 0.0) for mk in mks)
    net = sum(entry.get(mk, {}).get("t", 0.0) for mk in mks)
    kg = sum(entry.get(mk, {}).get("k", 0.0) for mk in mks)
    # Pedido conta uma vez em cada mês em que teve nota (a soma mês a mês do painel).
    orders = sum(len(entry.get(mk, {}).get("orders", ())) for mk in mks)
    return gross, net, kg, orders


def _root_order_totals(facts, root, mks, net):
    """Valor e peso do pedido das notas do grupo nos meses (o valor na base do painel)."""
    entry = facts["active"].get(root, {})
    value = sum(entry.get(mk, {}).get("pt" if net else "pn", 0.0) for mk in mks)
    kg = sum(entry.get(mk, {}).get("pk", 0.0) for mk in mks)
    return value, kg


def order_value_column(key="order_value", label="Valor do pedido"):
    return {"key": key, "label": label, "type": "money", "total": True}


def order_kg_column(key="order_kg", label="Peso do pedido"):
    return {"key": key, "label": label, "type": "kg", "total": True}


CUSTOMER_COLUMNS = [
    {"key": "customer", "label": "Cliente (grupo)", "href": "href", "sub": "sub"},
    {"key": "rep", "label": "Representante"},
    {"key": "value", "label": "Faturamento", "type": "money", "total": True, "strong": True},
    order_value_column(),
    {"key": "kg", "label": "Peso", "type": "kg", "total": True},
    order_kg_column(),
    {"key": "orders", "label": "Pedidos", "type": "int", "total": True},
]


def _breakdown_sections(facts, mks, basis):
    """Faturamento, peso e pedidos do período por unidade, família, representante e cliente."""
    names = panels._names()
    net = basis == sales_budget.BASIS_NET
    groups = {dimension: defaultdict(lambda: [0.0, 0.0, set(), set(), 0.0, 0.0]) for dimension in ("u", "f", "r")}
    wanted = set(mks)
    for mk, root, _code, rep, unit, family, order, kg, gross, net_value, order_kg, order_gross, order_net in facts["lines"]:
        if mk not in wanted:
            continue
        value = net_value if net else gross
        for dimension, key in (("u", unit), ("f", family), ("r", rep)):
            entry = groups[dimension][key]
            entry[0] += value
            entry[1] += kg
            entry[2].add((order, mk))
            entry[3].add(root)
            entry[4] += order_net if net else order_gross
            entry[5] += order_kg
    label = {
        "u": lambda key: dna.BUDGET_UNITS.get(key, f"Unidade {key}"),
        "f": family_label,
        "r": lambda key: _rep_name(names, key),
    }
    columns = lambda first: [  # noqa: E731
        {"key": "label", "label": first},
        {"key": "value", "label": "Faturamento", "type": "money", "total": True, "strong": True},
        order_value_column(),
        {"key": "kg", "label": "Peso", "type": "kg", "total": True},
        order_kg_column(),
        {"key": "price", "label": "R$/kg", "type": "dec", "digits": 2, "ratio": ["value", "kg"]},
        {"key": "orders", "label": "Pedidos", "type": "int", "total": True},
        {"key": "ticket", "label": "Ticket (R$/pedido)", "type": "money", "ratio": ["value", "orders"]},
        {"key": "customers", "label": "Clientes", "type": "int"},
    ]
    sections = []
    for dimension, title, first in (("u", "Por unidade", "Unidade"), ("f", "Por família", "Família"), ("r", "Por representante", "Representante")):
        rows = [{
            "label": label[dimension](key), "value": value, "kg": kg, "price": value / kg if kg else None,
            "orders": len(orders), "ticket": value / len(orders) if orders else None, "customers": len(roots),
            "order_value": order_value, "order_kg": order_kg,
        } for key, (value, kg, orders, roots, order_value, order_kg) in groups[dimension].items()]
        sections.append({"key": dimension, "label": title, "columns": columns(first), "rows": rows, "sort": {"key": "value", "dir": "desc"}, "empty": "Nada no período."})
    return sections


def drill(facts, indicator, year, months, basis, profile_url=None):
    """O que está por trás de um indicador num mês (ou de jan até o mês, no acumulado)."""
    months = sorted({month for month in months if 1 <= month <= 12}) or [1]
    mks = [month_key(year, month) for month in months]
    period = _period_text(year, months)
    info = INDICATOR_BY_KEY[indicator]
    net = basis == sales_budget.BASIS_NET
    names = panels._names()
    metrics = {mk: month_metrics(facts, mk) for mk in mks}
    sections = []
    summary = []
    if indicator in ("faturamento", "peso", "ticket", "preco"):
        value = sum((m["t"] if net else m["n"]) for m in metrics.values() if m)
        kg = sum(m["k"] for m in metrics.values() if m)
        order_value = sum((m["pt"] if net else m["pn"]) for m in metrics.values() if m)
        order_kg = sum(m["pk"] for m in metrics.values() if m)
        orders = sum(len(m["orders"]) for m in metrics.values() if m)
        summary = [
            {"label": "Faturamento", "value": _money(value), "note": sales_budget.BASIS_LABELS.get(basis, basis)},
            {"label": "Valor do pedido", "value": _money(order_value), "note": ORDER_NOTE},
            {"label": "Peso", "value": _kg(kg)},
            {"label": "Peso do pedido", "value": _kg(order_kg)},
            {"label": "Pedidos", "value": _int_text(orders), "note": f"ticket {_money(value / orders) if orders else '–'}"},
            {"label": "Preço médio", "value": f"{_money(value / kg)}/kg" if kg else "–"},
        ]
        sections = _breakdown_sections(facts, mks, basis)
        roots = set()
        for m in metrics.values():
            if m:
                roots |= m["buyers"]
        customer_rows = []
        for root in roots:
            gross, net_value, root_kg, root_orders = _root_totals(facts, root, mks)
            root_order_value, root_order_kg = _root_order_totals(facts, root, mks, net)
            customer_rows.append({**_root_row(facts, root, profile_url, names), "value": net_value if net else gross, "kg": root_kg, "orders": root_orders,
                                  "order_value": root_order_value, "order_kg": root_order_kg})
        sections.append({"key": "clientes", "label": "Por cliente", "columns": CUSTOMER_COLUMNS, "rows": customer_rows,
                         "sort": {"key": "value", "dir": "desc"}, "groupBy": ["rep"], "empty": "Nenhum cliente no período."})
        if indicator == "ticket":
            sections.insert(0, _orders_section(facts, mks, basis, profile_url))
        return {"title": f"{info['label']} · {period}", "subtitle": info["definition"], "summary": summary, "sections": sections}
    if indicator == "pedidos":
        section = _orders_section(facts, mks, basis, profile_url)
        total = sum(row["value"] for row in section["rows"])
        summary = [
            {"label": "Pedidos", "value": _int_text(len(section["rows"]))},
            {"label": "Faturamento", "value": _money(total)},
            {"label": "Valor do pedido", "value": _money(sum(row["order_value"] for row in section["rows"])), "note": ORDER_NOTE},
            {"label": "Ticket médio", "value": _money(total / len(section["rows"])) if section["rows"] else "–"},
        ]
        breakdown = [item for item in _breakdown_sections(facts, mks, basis) if item["key"] in ("u", "r")]
        return {"title": f"{info['label']} · {period}", "subtitle": info["definition"], "summary": summary, "sections": [section] + breakdown}
    # Indicadores de clientes: a lista de grupos de cada mês, com o histórico que explica o evento.
    events = []
    attribute = {"positivacao": "buyers", "novos": "new", "reativacao": "react", "perdidos": "lost"}[indicator]
    for mk, m in metrics.items():
        if not m:
            continue
        for root in m[attribute]:
            events.append((mk, root))
    rows = []
    for mk, root in events:
        base = _root_row(facts, root, profile_url, names)
        active = sorted(item for item, entry in facts["active"].get(root, {}).items() if entry.get("n", 0) > 0)
        before = [item for item in active if item < mk]
        last_before = before[-1] if before else None
        year_window = range(mk - 12, mk)
        gross12, net12, kg12, _orders12 = _root_totals(facts, root, year_window)
        gross_now, net_now, kg_now, orders_now = _root_totals(facts, root, [mk])
        order_now, order_kg_now = _root_order_totals(facts, root, [mk], net)
        first_mk = (facts["roots"].get(root) or {}).get("first_mk")
        row = {**base, "month": month_label(mk), "value": net_now if net else gross_now, "kg": kg_now, "orders": orders_now,
               "order_value": order_now, "order_kg": order_kg_now, "order12": _root_order_totals(facts, root, year_window, net)[0],
               "first": month_label(first_mk) if first_mk is not None else "–",
               "last_before": month_label(last_before) if last_before is not None else "–",
               "gap": (mk - last_before - 1) if last_before is not None else None,
               "value12": net12 if net else gross12, "months12": sum(1 for item in active if mk - 12 <= item < mk)}
        if indicator == "perdidos":
            last = [item for item in active if item <= mk]
            row["last"] = month_label(last[-1]) if last else "–"
            row["value12"] = _value_of(_root_totals(facts, root, range(mk - 15, mk - 2)), net)
            row["order12"] = _root_order_totals(facts, root, range(mk - 15, mk - 2), net)[0]
            row["months12"] = sum(1 for item in active if mk - 15 <= item < mk - 2)
        rows.append(row)
    columns = [{"key": "customer", "label": "Cliente (grupo)", "href": "href", "sub": "sub"}, {"key": "rep", "label": "Representante"}]
    if len(months) > 1:
        columns.append({"key": "month", "label": "Mês"})
    if indicator == "positivacao":
        columns += [{"key": "value", "label": "Faturamento", "type": "money", "total": True, "strong": True}, order_value_column(),
                    {"key": "kg", "label": "Peso", "type": "kg", "total": True}, order_kg_column(),
                    {"key": "orders", "label": "Pedidos", "type": "int", "total": True}, {"key": "months12", "label": "Meses com compra (12 antes)", "type": "int"}]
        sort = {"key": "value", "dir": "desc"}
    elif indicator == "novos":
        columns += [{"key": "first", "label": "1ª compra"}, {"key": "value", "label": "Faturamento", "type": "money", "total": True, "strong": True},
                    order_value_column(), {"key": "kg", "label": "Peso", "type": "kg", "total": True}, order_kg_column(),
                    {"key": "orders", "label": "Pedidos", "type": "int", "total": True}]
        sort = {"key": "value", "dir": "desc"}
    elif indicator == "reativacao":
        columns += [{"key": "last_before", "label": "Compra anterior"}, {"key": "gap", "label": "Meses sem comprar", "type": "int"},
                    {"key": "value", "label": "Faturamento na volta", "type": "money", "total": True, "strong": True},
                    order_value_column(label="Valor do pedido na volta"),
                    {"key": "value12", "label": "Faturamento nos 12 meses antes", "type": "money", "total": True},
                    order_value_column("order12", "Valor do pedido nos 12 meses antes")]
        sort = {"key": "value", "dir": "desc"}
    else:
        columns += [{"key": "last", "label": "Última compra"}, {"key": "value12", "label": "Faturamento nos 12 meses até a última compra", "type": "money", "total": True, "strong": True},
                    order_value_column("order12", "Valor do pedido nos 12 meses até a última compra"),
                    {"key": "months12", "label": "Meses com compra (12 meses)", "type": "int"}, {"key": "first", "label": "Cliente desde"}]
        sort = {"key": "value12", "dir": "desc"}
    by_rep = defaultdict(lambda: [0, 0.0, 0.0])
    for row in rows:
        by_rep[row["rep"]][0] += 1
        by_rep[row["rep"]][1] += row.get("value12" if indicator == "perdidos" else "value") or 0
        by_rep[row["rep"]][2] += row.get("order12" if indicator == "perdidos" else "order_value") or 0
    total_value = sum((row.get("value12") if indicator == "perdidos" else row.get("value")) or 0 for row in rows)
    total_order = sum((row.get("order12") if indicator == "perdidos" else row.get("order_value")) or 0 for row in rows)
    count = len(rows) if len(months) == 1 else len({root for _mk, root in events})
    summary = [
        {"label": info["label"].split(" (")[0], "value": _int_text(count), "note": "no mês" if len(months) == 1 else f"{_int_text(len(rows))} ocorrências em {len(months)} meses"},
        {"label": "Faturamento nos 12 meses antes" if indicator == "perdidos" else "Faturamento", "value": _money(total_value)},
        {"label": "Valor do pedido nos 12 meses antes" if indicator == "perdidos" else "Valor do pedido", "value": _money(total_order), "note": ORDER_NOTE},
        {"label": "Representantes", "value": _int_text(len(by_rep))},
    ]
    sections = [
        {"key": "clientes", "label": "Clientes", "columns": columns, "rows": rows, "sort": sort, "groupBy": ["rep"] + (["month"] if len(months) > 1 else []),
         "empty": "Nenhum cliente neste ponto."},
        {"key": "representantes", "label": "Por representante",
         "columns": [{"key": "rep", "label": "Representante"}, {"key": "count", "label": "Clientes", "type": "int", "total": True, "strong": True},
                     {"key": "value", "label": "Faturamento nos 12 meses antes" if indicator == "perdidos" else "Faturamento", "type": "money", "total": True},
                     order_value_column(label="Valor do pedido nos 12 meses antes" if indicator == "perdidos" else "Valor do pedido")],
         "rows": [{"rep": rep, "count": count, "value": value, "order_value": order_value} for rep, (count, value, order_value) in by_rep.items()],
         "sort": {"key": "count", "dir": "desc"}, "empty": "Nenhum representante."},
    ]
    return {"title": f"{info['label']} · {period}", "subtitle": info["definition"], "summary": summary, "sections": sections}


def _orders_section(facts, mks, basis, profile_url, only_root=None):
    names = panels._names()
    net = basis == sales_budget.BASIS_NET
    wanted = set(mks)
    orders = {}
    for mk, root, code, rep, unit, _family, order, kg, gross, net_value, order_kg, order_gross, order_net in facts["lines"]:
        if mk not in wanted or (only_root is not None and root != only_root):
            continue
        # No acumulado o pedido conta em cada mês em que teve nota, como a soma mês a mês do painel.
        entry = orders.setdefault((order, mk) if len(wanted) > 1 else order, {
            "order": order.split("-")[-1], "branch": order, "root": root, "code": code, "rep": rep, "units": set(),
            "value": 0.0, "kg": 0.0, "order_value": 0.0, "order_kg": 0.0, "month": month_label(mk)})
        entry["value"] += net_value if net else gross
        entry["kg"] += kg
        entry["order_value"] += order_net if net else order_gross
        entry["order_kg"] += order_kg
        entry["units"].add(dna.BUDGET_UNITS.get(unit, str(unit)))
    rows = []
    for entry in orders.values():
        customer = facts["customers"].get(entry["code"]) or {}
        rows.append({
            "order": entry["order"], "month": entry["month"], "customer": customer.get("name") or f"Cliente {entry['code']}",
            "href": profile_url(entry["code"]) if profile_url else None, "sub": str(entry["code"]),
            "rep": _rep_name(names, entry["rep"]),
            "unit": ", ".join(sorted(entry["units"])), "value": entry["value"], "kg": entry["kg"],
            "order_value": entry["order_value"], "order_kg": entry["order_kg"],
        })
    columns = [
        {"key": "order", "label": "Pedido", "nowrap": True}, {"key": "customer", "label": "Cliente", "href": "href", "sub": "sub"},
        {"key": "rep", "label": "Representante"}, {"key": "unit", "label": "Unidade"},
        {"key": "value", "label": "Faturamento", "type": "money", "total": True, "strong": True}, order_value_column(),
        {"key": "kg", "label": "Peso", "type": "kg", "total": True}, order_kg_column(),
    ]
    if len(mks) > 1:
        columns.insert(1, {"key": "month", "label": "Mês"})
    return {"key": "pedidos", "label": "Pedidos", "columns": columns, "rows": rows, "sort": {"key": "value", "dir": "desc"},
            "groupBy": ["customer", "rep", "unit"] + (["month"] if len(mks) > 1 else []), "empty": "Nenhum pedido no período."}


def customer_drill(facts, root, year, month, basis, profile_url=None):
    """Um grupo de clientes do top 100: mês a mês contra o ano anterior, famílias e pedidos de jan até o mês."""
    info = facts["roots"].get(root)
    if info is None:
        return None
    net = basis == sales_budget.BASIS_NET
    now_mks = [month_key(year, item) for item in range(1, month + 1)]
    by_month = []
    for item in range(1, 13):
        now = _root_totals(facts, root, [month_key(year, item)])
        before = _root_totals(facts, root, [month_key(year - 1, item)])
        order_value, order_kg = _root_order_totals(facts, root, [month_key(year, item)], net)
        by_month.append({
            "month": f"{MONTHS_SHORT[item - 1]}/{year}", "order": item, "value": _value_of(now, net), "kg": now[2], "orders": now[3],
            "previous": _value_of(before, net), "change": change(_value_of(now, net), _value_of(before, net)),
            "order_value": order_value, "order_kg": order_kg,
        })
    families = defaultdict(lambda: [0.0, 0.0, set(), 0.0, 0.0])
    wanted = set(now_mks)
    for mk, line_root, _code, _rep, _unit, family, order, kg, gross, net_value, order_kg, order_gross, order_net in facts["lines"]:
        if line_root != root or mk not in wanted:
            continue
        entry = families[family]
        entry[0] += net_value if net else gross
        entry[1] += kg
        entry[2].add((order, mk))
        entry[3] += order_net if net else order_gross
        entry[4] += order_kg
    total = _root_totals(facts, root, now_mks)
    total_order, total_order_kg = _root_order_totals(facts, root, now_mks, net)
    previous = _root_totals(facts, root, [month_key(year - 1, item) for item in range(1, month + 1)])
    first_mk = info.get("first_mk")
    names = panels._names()
    codes = info.get("codes") or []
    return {
        "title": info.get("name") or root,
        "subtitle": f"Grupo com {len(codes)} código(s) de cliente · {info.get('place') or ''} · representante {_rep_name(names, info.get('rep'))}",
        "summary": [
            {"label": f"Jan a {MONTHS_SHORT[month - 1]}/{year}", "value": _money(_value_of(total, net)), "note": _kg(total[2])},
            {"label": f"Valor do pedido · jan a {MONTHS_SHORT[month - 1]}/{year}", "value": _money(total_order), "note": _kg(total_order_kg)},
            {"label": f"Mesmo período de {year - 1}", "value": _money(_value_of(previous, net)),
             "note": (lambda value: f"{value * 100:+.1f}%".replace(".", ",") if value is not None else "sem base")(change(_value_of(total, net), _value_of(previous, net)))},
            {"label": "Pedidos", "value": _int_text(total[3])},
            {"label": "Cliente desde", "value": month_label(first_mk) if first_mk is not None else "–"},
        ],
        "sections": [
            {"key": "meses", "label": "Mês a mês",
             "columns": [{"key": "month", "label": "Mês"}, {"key": "value", "label": f"Faturamento {year}", "type": "money", "total": True, "strong": True},
                         order_value_column(label=f"Valor do pedido {year}"),
                         {"key": "previous", "label": f"Faturamento {year - 1}", "type": "money", "total": True},
                         {"key": "change", "label": "Variação", "type": "pct", "digits": 1, "ratio": ["value", "previous"]},
                         {"key": "kg", "label": "Peso", "type": "kg", "total": True}, order_kg_column(),
                         {"key": "orders", "label": "Pedidos", "type": "int", "total": True}],
             "rows": by_month, "empty": "Sem faturamento."},
            {"key": "familias", "label": "Por família",
             "columns": [{"key": "label", "label": "Família"}, {"key": "value", "label": "Faturamento", "type": "money", "total": True, "strong": True},
                         order_value_column(), {"key": "kg", "label": "Peso", "type": "kg", "total": True}, order_kg_column(),
                         {"key": "price", "label": "R$/kg", "type": "dec", "digits": 2, "ratio": ["value", "kg"]},
                         {"key": "orders", "label": "Pedidos", "type": "int", "total": True}],
             "rows": [{"label": family_label(family), "value": value, "kg": kg, "price": value / kg if kg else None, "orders": len(orders),
                       "order_value": order_value, "order_kg": order_kg}
                      for family, (value, kg, orders, order_value, order_kg) in families.items()],
             "sort": {"key": "value", "dir": "desc"}, "empty": "Sem faturamento no período."},
            _orders_section(facts, now_mks, basis, profile_url, only_root=root),
        ],
        "codes": codes,
    }


# ---------------------------------------------------------------------------
# Composição do mês (aba de cada indicador): o que explica o desvio
# ---------------------------------------------------------------------------

COMPOSITION_DIMS = {"f": "Por família", "r": "Por representante", "u": "Por unidade", "c": "Por cliente"}
# Dimensões de cada indicador, na ordem em que aparecem na aba.
COMPOSITION_PLAN = {
    "faturamento": ("f", "r", "u", "c"), "peso": ("f", "r", "u", "c"), "positivacao": ("r", "u", "f", "c"),
    "novos": ("r", "u", "f"), "reativacao": ("r", "u", "f"), "perdidos": ("r", "u", "f"),
    "pedidos": ("r", "u", "f", "c"), "ticket": ("r", "u", "f"), "preco": ("f", "r", "u", "c"),
}
COMPOSITION_CLIENTS = 40
# Positivação por cliente: todos os que compraram num dos dois meses (quem entrou, quem saiu e quem manteve).
COMPOSITION_BUYERS = 800
BUYER_ORDER = {"perdido": 0, "ganho": 1, "manteve": 2}
_EVENTS = {"novos": "new", "reativacao": "react", "perdidos": "lost"}
_RATIO_VOLUME = {"preco": "kg", "ticket": "orders"}
_SHARE = ("faturamento", "peso")  # os que se repartem sem sobra (cada linha de nota cai num item só)


def _composition_measures(indicator, entries, metrics, places, mk, dim):
    """{item da dimensão: valor do indicador no mês}."""
    if indicator in _EVENTS:
        # Grupos do evento contados onde compraram: no mês ou, nos perdidos, no mês da última compra (3 antes).
        where = mk - 3 if indicator == "perdidos" else mk
        counts = defaultdict(int)
        for root in metrics[mk][_EVENTS[indicator]]:
            for key in (places[where].get(root) or {}).get(dim, ()):
                counts[key] += 1
        return dict(counts)
    result = {}
    for key, (value, kg, orders, by_root, _order_value, _order_kg) in entries[mk][dim].items():
        if indicator == "faturamento":
            result[key] = value
        elif indicator == "peso":
            result[key] = kg
        elif indicator == "pedidos":
            result[key] = len(orders)
        elif indicator == "positivacao":
            result[key] = sum(1 for amount in by_root.values() if amount > 0)
        elif indicator == "preco":
            result[key] = value / kg if kg else None
        elif indicator == "ticket":
            result[key] = value / len(orders) if orders else None
    return result


def _composition_orders(indicator, entries, mk, dim):
    """{item da dimensão: valor (no faturamento) ou peso (no peso) do pedido das notas do mês}."""
    position = 4 if indicator == "faturamento" else 5
    return {key: entry[position] for key, entry in entries[mk][dim].items()}


def composition(facts, year, month, basis, profile_url=None):
    """Cada indicador do mês aberto por família, representante, unidade e cliente, contra o mesmo mês do ano
    anterior. Clientes: os 40 que mais mudaram (no preço médio, os de maior volume)."""
    net = basis == sales_budget.BASIS_NET
    now_mk = month_key(year, month)
    before_mk = now_mk - 12
    wanted = {now_mk, before_mk, now_mk - 3, before_mk - 3}
    # Por item: faturado, peso, pedidos, faturado por grupo de clientes e o valor e o peso do pedido das notas.
    entries = {mk: {dim: defaultdict(lambda: [0.0, 0.0, set(), defaultdict(float), 0.0, 0.0]) for dim in COMPOSITION_DIMS} for mk in wanted}
    places = {mk: defaultdict(lambda: {dim: set() for dim in COMPOSITION_DIMS}) for mk in wanted}
    for mk, root, _code, rep, unit, family, order, kg, gross, net_value, order_kg, order_gross, order_net in facts["lines"]:
        if mk not in wanted:
            continue
        for dim, key in (("f", family), ("r", rep), ("u", unit), ("c", root)):
            entry = entries[mk][dim][key]
            entry[0] += net_value if net else gross
            entry[1] += kg
            entry[2].add(order)
            entry[3][root] += gross
            entry[4] += order_net if net else order_gross
            entry[5] += order_kg
            places[mk][root][dim].add(key)
    metrics = {mk: month_metrics(facts, mk) for mk in (now_mk, before_mk)}
    totals = {mk: indicator_values(metrics[mk], basis) for mk in (now_mk, before_mk)}
    names = panels._names()
    labels = {
        "f": family_label,
        "r": lambda key: _rep_name(names, key),
        "u": lambda key: dna.BUDGET_UNITS.get(key, f"Unidade {key}"),
        "c": lambda key: (facts["roots"].get(key) or {}).get("name") or str(key),
    }
    result = {}
    for indicator in INDICATORS:
        key = indicator["key"]
        ratio = key in _RATIO_VOLUME
        total_now = totals[now_mk][key]
        dims = []
        # Numa filial, "por unidade" seria ela só.
        plan = [dim for dim in COMPOSITION_PLAN[key] if dim != "u" or facts.get("unit") is None]
        for dim in plan:
            now = _composition_measures(key, entries, metrics, places, now_mk, dim)
            before = _composition_measures(key, entries, metrics, places, before_mk, dim)
            orders_now = _composition_orders(key, entries, now_mk, dim) if key in ORDER_COMPANIONS else None
            orders_before = _composition_orders(key, entries, before_mk, dim) if key in ORDER_COMPANIONS else None
            rows = []
            for item in set(now) | set(before):
                if ratio:
                    current, previous = now.get(item), before.get(item)
                else:
                    current, previous = now.get(item) or 0, before.get(item) or 0
                if not current and not previous:
                    continue
                row = {
                    "key": str(item), "label": labels[dim](item), "now": current, "before": previous,
                    "delta": current - previous if current is not None and previous is not None else None,
                    "change": change(current, previous),
                    "share": current / total_now if key in _SHARE and total_now else None,
                }
                if orders_now is not None:
                    row["order_now"], row["order_before"] = orders_now.get(item) or 0.0, orders_before.get(item) or 0.0
                if ratio:
                    entry = entries[now_mk][dim].get(item)
                    row["volume"] = (entry[1] if key == "preco" else len(entry[2])) if entry else 0
                if dim == "c":
                    info = facts["roots"].get(item) or {}
                    codes = info.get("codes") or []
                    row["sub"] = " · ".join(part for part in (f"{len(codes)} códigos" if len(codes) > 1 else "", info.get("place") or "") if part)
                    row["href"] = profile_url(info["main"]) if profile_url and info.get("main") else None
                    row["root"] = item
                    if key == "positivacao":
                        # Comprou (1) ou não (0) em cada mês; o faturamento de cada um mostra o peso do ganho ou da perda.
                        row["situation"] = "manteve" if current and previous else "ganho" if current else "perdido"
                        row["value_now"] = (entries[now_mk]["c"].get(item) or [0.0])[0]
                        row["value_before"] = (entries[before_mk]["c"].get(item) or [0.0])[0]
                        row["order_value_now"] = (entries[now_mk]["c"].get(item) or [0.0] * 6)[4]
                        row["order_value_before"] = (entries[before_mk]["c"].get(item) or [0.0] * 6)[4]
                rows.append(row)
            count = len(rows)
            summary = None
            if dim == "c" and key == "positivacao":
                # Perdidos primeiro (pelo que compravam), depois os ganhos e os que mantiveram (pelo que compraram agora).
                rows.sort(key=lambda row: (BUYER_ORDER[row["situation"]], -(row["value_before"] if row["situation"] == "perdido" else row["value_now"])))
                summary = {name: sum(1 for row in rows if row["situation"] == name) for name in BUYER_ORDER}
                rows = rows[:COMPOSITION_BUYERS]
            elif dim == "c":
                rows.sort(key=(lambda row: -(row.get("volume") or 0)) if ratio else (lambda row: -abs(row["delta"] or 0)))
                rows = rows[:COMPOSITION_CLIENTS]
            else:
                rows.sort(key=lambda row: (row["now"] is None, -(row["now"] or 0)))
            dims.append({"key": dim, "label": COMPOSITION_DIMS[dim], "rows": rows, "count": count, "limited": count > len(rows), "summary": summary})
        total = {"now": total_now, "before": totals[before_mk][key]}
        if key in ORDER_COMPANIONS:
            total["order_now"], total["order_before"] = totals[now_mk][ORDER_COMPANIONS[key]], totals[before_mk][ORDER_COMPANIONS[key]]
        result[key] = {"dims": dims, "total": total, "ratio": ratio, "volume": _RATIO_VOLUME.get(key), "order": key in ORDER_COMPANIONS}
    return {"year": year, "month": month, "label": month_label(now_mk), "previous_label": month_label(before_mk), "indicators": result}


# ---------------------------------------------------------------------------
# Top 100 clientes
# ---------------------------------------------------------------------------

def top_customers(facts, year, month, basis, limit=100):
    """Grupos de clientes por faturamento de jan até o mês, com o mesmo período do ano anterior e a curva ABC."""
    net = basis == sales_budget.BASIS_NET
    now_mks = [month_key(year, item) for item in range(1, month + 1)]
    before_mks = [month_key(year - 1, item) for item in range(1, month + 1)]
    names = panels._names()
    now_set = set(now_mks)
    rows = []
    for root, by_month in facts["active"].items():
        gross, net_value, kg, orders = _root_totals(facts, root, now_mks)
        value = net_value if net else gross
        order_value, order_kg = _root_order_totals(facts, root, now_mks, net)
        previous = _value_of(_root_totals(facts, root, before_mks), net)
        if value <= 0 and previous <= 0:
            continue
        info = facts["roots"].get(root) or {}
        bought = sorted(mk for mk, entry in by_month.items() if entry.get("n", 0) > 0 and mk <= now_mks[-1])
        recent = [mk for mk in bought if mk >= now_mks[-1] - 1]
        first_mk = info.get("first_mk")
        rows.append({
            "root": root, "name": info.get("name") or root, "main": info.get("main"), "codes": info.get("codes") or [],
            "place": info.get("place") or "", "rep": _rep_name(names, info.get("rep")),
            "value": value, "kg": kg, "orders": orders, "previous": previous, "order_value": order_value, "order_kg": order_kg,
            "change": change(value, previous), "price": value / kg if kg else None,
            "months": sum(1 for mk in bought if mk in now_set), "last": month_label(bought[-1]) if bought else "–",
            "is_new": first_mk is not None and first_mk >= now_mks[0], "idle": bool(bought) and not recent and value > 0,
        })
    rows.sort(key=lambda row: row["value"], reverse=True)
    total = sum(row["value"] for row in rows if row["value"] > 0)
    running = 0.0
    for position, row in enumerate(rows, start=1):
        row["rank"] = position
        running += max(row["value"], 0.0)
        row["share"] = row["value"] / total if total else None
        row["cumulative"] = running / total if total else None
        row["abc"] = "A" if row["cumulative"] is not None and row["cumulative"] - (row["share"] or 0) < 0.8 else ("B" if row["cumulative"] is not None and row["cumulative"] - (row["share"] or 0) < 0.95 else "C")
    top = rows[:limit]
    previous_total = sum(row["previous"] for row in rows if row["previous"] > 0)
    return {
        "rows": top, "count": len([row for row in rows if row["value"] > 0]), "total": total, "previous_total": previous_total,
        "top_total": sum(row["value"] for row in top), "top_share": (sum(row["value"] for row in top) / total) if total else None,
        "order_total": sum(row["order_value"] for row in rows), "order_kg_total": sum(row["order_kg"] for row in rows),
        "top_order_total": sum(row["order_value"] for row in top),
        "abc": {letter: sum(1 for row in rows if row["value"] > 0 and row["abc"] == letter) for letter in "ABC"},
        "lost_value": sum(row["previous"] for row in rows if row["value"] <= 0),
        "lost_count": sum(1 for row in rows if row["value"] <= 0 and row["previous"] > 0),
    }


def available_years(today):
    return [today.year - 1, today.year] + ([today.year + 1] if today.month >= 10 else [])


def days_in_month(year, month):
    return calendar.monthrange(year, month)[1]


def parse_date(text):
    text = str(text or "").strip()
    if not text:
        return None
    for pattern in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"Data inválida: {text}")


__all__ = [
    "INDICATORS", "INDICATOR_BY_KEY", "TYPED_GOALS", "STATUS_LABELS", "build_facts", "load_facts", "month_metrics",
    "indicator_values", "year_values", "goal_series", "status_of", "accumulate", "panel_data", "current_month_summary",
    "drill", "top_customers", "default_month", "root_of", "parse_number", "parse_date", "tolerance", "date",
    "composition", "ritual", "minutes", "fmt_value", "month_status", "note_required",
]
