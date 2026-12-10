"""Comitê Comercial do Dashes: regras dos 9 indicadores (cliente = raiz do CNPJ, novos, reativação, perdidos,
pedidos, ticket e preço), status e acumulado da planilha, "Expandir dados", top 100 e as telas (justificativas,
ações e decisões, metas digitadas). Nenhum teste toca o ERP: as linhas de nota são simuladas."""

import datetime
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import budget_panel, committee, panels, sales_budget
from .models import CommitteeAction, CommitteeMonthClose, CommitteeNote, CommitteeValue, Dashboard, DashboardAccess

User = get_user_model()
TODAY = datetime.date(2026, 6, 15)
NAMES = {"reps": {10048: "Representante Um", 10071: "Representante Dois"}, "branches": {"1-1": "Matriz"}}

CUSTOMERS = [
    # Dois códigos do mesmo grupo (raiz 11111111): contam como um cliente.
    {"cliente": 100, "primeira": datetime.datetime(2025, 1, 10), "ultima": datetime.datetime(2026, 2, 5), "nome": "COOP ALFA", "fantasia": "ALFA",
     "documento": 11111111000101, "tipo": "J", "cidade": "CHAPECO", "uf": "SC"},
    {"cliente": 101, "primeira": datetime.datetime(2025, 6, 1), "ultima": datetime.datetime(2026, 1, 20), "nome": "COOP ALFA FILIAL", "fantasia": "",
     "documento": 11111111000282, "tipo": "J", "cidade": "XAXIM", "uf": "SC"},
    {"cliente": 200, "primeira": datetime.datetime(2026, 3, 2), "ultima": datetime.datetime(2026, 3, 2), "nome": "BETA LTDA", "fantasia": "",
     "documento": 22222222000101, "tipo": "J", "cidade": "CAXIAS DO SUL", "uf": "RS"},
    {"cliente": 300, "primeira": datetime.datetime(2024, 1, 5), "ultima": datetime.datetime(2026, 5, 3), "nome": "JOAO PRODUTOR", "fantasia": "",
     "documento": 12345678901, "tipo": "F", "cidade": "SERAFINA CORREA", "uf": "RS"},
]


def line(month, order, customer, kg, gross, net, **values):
    row = {"mes": datetime.datetime(2026, month, 1), "empresa": 1, "filial": 1, "pedido": order, "cliente": customer, "representante": 10048,
           "filial_producao": 1, "familia": "FILME IMPRESSO (KG)", "bi_laminado": 0, "serafina": 0, "peso": kg, "bruto": gross, "sem_impostos": net}
    row.update(values)
    return row


LINES = [
    line(1, 1, 100, 100, 1000, 800),
    line(1, 2, 101, 50, 500, 400),
    line(1, 3, 300, 20, 300, 240, representante=10071),
    line(2, 4, 100, 80, 900, 720),
    line(3, 5, 200, 60, 660, 528),
    line(5, 6, 300, 30, 420, 336, representante=10071),
    line(5, 7, 200, 40, 440, 352),
    # Fora do recorte: aparas (grupo sem meta) e outra empresa.
    line(5, 8, 200, 500, 100, 90, familia="APARAS LISAS FLEXIVEIS"),
    line(5, 9, 200, 70, 700, 560, empresa=2),
]


def fake_facts():
    facts = committee.build_facts(LINES, CUSTOMERS)
    facts["start_mk"] = committee.month_key(2024, 1) - committee.LOOKBACK
    facts["loaded_at"] = "10:00:00"
    return facts


def fake_load(year, today, unit=None):
    facts = fake_facts()
    return facts if unit is None else committee.unit_facts(facts, unit)


def fake_goals(year=2026, unit=None):
    return {"faturamento": [2000.0] * 12, "peso": [150.0] * 12, "basis": sales_budget.BASIS_GROSS, "sources": {"units": "orcamento", "reps": "pbix"}}


class NamesMixin:
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(panels, "_names", return_value=NAMES)
        patcher.start()
        self.addCleanup(patcher.stop)


# ---------------------------------------------------------------------------
# Regras
# ---------------------------------------------------------------------------

class CommitteeRulesTests(SimpleTestCase):
    def test_customer_group_is_the_cnpj_root_or_the_cpf(self):
        self.assertEqual(committee.root_of(11111111000101, "J", 100), "J11111111")
        self.assertEqual(committee.root_of(11111111000282, "J", 101), "J11111111")
        self.assertEqual(committee.root_of(1234567000189, "J", 5), "J01234567")  # CNPJ guardado como número perde o zero
        self.assertEqual(committee.root_of(12345678901, "F", 300), "F12345678901")
        self.assertEqual(committee.root_of(2345678901, None, 301), "F02345678901")
        self.assertEqual(committee.root_of(None, "J", 7), "C7")
        self.assertEqual(committee.root_of(0, "J", 8), "C8")

    def test_minutes_numbers(self):
        self.assertEqual(committee.fmt_value("money", 32351153.66), "R$ 32.351.154")
        self.assertEqual(committee.fmt_value("kg", 1246736.0), "1.247 t")
        self.assertEqual(committee.fmt_value("price", 25.954), "R$ 25,95/kg")
        self.assertEqual(committee.fmt_value("pct", 0.181), "+18,1%")
        self.assertEqual(committee.fmt_value("pct", -0.05), "-5,0%")
        self.assertEqual(committee.fmt_value("int", 201), "201")
        self.assertEqual(committee.fmt_value("int", 36.8), "36,8")
        self.assertEqual(committee.fmt_value("money", None), "–")

    def test_numbers_typed_in_portuguese(self):
        cases = {"1.234": "1234", "1.234,5": "1234.5", "1234.5": "1234.5", "12%": "12", "0,05": "0.05", "25.447.198": "25447198", " ": None, "": None}
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(committee.parse_number(text), None if expected is None else Decimal(expected))
        with self.assertRaises(ValueError):
            committee.parse_number("abc")
        self.assertEqual(committee.parse_date("31/12/2026"), datetime.date(2026, 12, 31))
        self.assertEqual(committee.parse_date("2026-12-31"), datetime.date(2026, 12, 31))
        with self.assertRaises(ValueError):
            committee.parse_date("31-12")

    def test_status_follows_the_spreadsheet(self):
        self.assertEqual(committee.status_of(100, 100, "up", 0.05), "no_alvo")
        self.assertEqual(committee.status_of(96, 100, "up", 0.05), "atencao")
        self.assertEqual(committee.status_of(95, 100, "up", 0.05), "atencao")
        self.assertEqual(committee.status_of(94, 100, "up", 0.05), "abaixo")
        self.assertEqual(committee.status_of(10, 10, "down", 0.05), "no_alvo")
        self.assertEqual(committee.status_of(10.5, 10, "down", 0.05), "atencao")
        self.assertEqual(committee.status_of(11, 10, "down", 0.05), "abaixo")
        self.assertEqual(committee.status_of(10, None, "up", 0.05), "sem_meta")
        self.assertEqual(committee.status_of(10, 0, "up", 0.05), "sem_meta")
        self.assertEqual(committee.status_of(None, 10, "up", 0.05), "sem_dado")
        self.assertEqual(committee.status_of(5, 10, "up", 0.05, running=True), "andamento")

    def test_accumulated_sum_average_and_ratio(self):
        series = {key: [None] * 12 for key in committee.INDICATOR_BY_KEY}
        series["faturamento"][:3] = [100.0, 200.0, 300.0]
        series["pedidos"][:3] = [1, 2, 3]
        series["peso"][:3] = [10.0, 10.0, 10.0]
        series["positivacao"][:3] = [10, 20, 30]
        self.assertEqual(committee.accumulate(committee.INDICATOR_BY_KEY["faturamento"], series, 3), 600.0)
        self.assertEqual(committee.accumulate(committee.INDICATOR_BY_KEY["positivacao"], series, 3), 20)
        self.assertEqual(committee.accumulate(committee.INDICATOR_BY_KEY["ticket"], series, 3), 100.0)
        self.assertEqual(committee.accumulate(committee.INDICATOR_BY_KEY["preco"], series, 3), 20.0)
        self.assertIsNone(committee.accumulate(committee.INDICATOR_BY_KEY["faturamento"], series, 4))  # abril sem dado
        self.assertIsNone(committee.accumulate(committee.INDICATOR_BY_KEY["novos"], series, 1))

    def test_default_month_is_the_last_closed(self):
        self.assertEqual(committee.default_month(2026, TODAY), 5)
        self.assertEqual(committee.default_month(2025, TODAY), 12)
        self.assertEqual(committee.default_month(2026, datetime.date(2026, 1, 10)), 1)


class CommitteeFactsTests(NamesMixin, SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.facts = fake_facts()

    def metrics(self, month):
        return committee.month_metrics(self.facts, committee.month_key(2026, month))

    def test_only_the_budget_scope_counts(self):
        may = self.metrics(5)
        self.assertEqual((may["n"], may["k"]), (860.0, 70.0))  # sem as aparas e sem a outra empresa
        self.assertEqual(may["orders"], {"1-1-6", "1-1-7"})

    def test_two_codes_of_the_same_group_are_one_customer(self):
        january = committee.indicator_values(self.metrics(1), sales_budget.BASIS_GROSS)
        self.assertEqual(january["positivacao"], 2)
        self.assertEqual(january["pedidos"], 3)
        self.assertEqual(january["faturamento"], 1800.0)
        self.assertEqual(january["ticket"], 600.0)
        self.assertEqual(january["preco"], 1800.0 / 170.0)
        root = self.facts["roots"]["J11111111"]
        self.assertEqual(root["codes"], [100, 101])
        self.assertEqual(root["name"], "COOP ALFA")  # o código que mais comprou dá o nome
        self.assertEqual(root["first_mk"], committee.month_key(2025, 1))

    def test_new_reactivated_and_lost(self):
        march = self.metrics(3)
        self.assertEqual(march["new"], {"J22222222"})
        may = self.metrics(5)
        self.assertEqual(may["react"], {"F12345678901"})  # comprou em jan, nada em fev-abr, voltou em maio
        self.assertEqual(may["lost"], {"J11111111"})  # última compra em fev: completou 3 meses sem compra em maio
        april = self.metrics(4)
        self.assertEqual(april["lost"], {"F12345678901"})  # última compra em jan
        self.assertEqual(self.metrics(2)["react"], set())

    def test_net_basis_uses_the_value_without_taxes(self):
        january = committee.indicator_values(self.metrics(1), sales_budget.BASIS_NET)
        self.assertEqual(january["faturamento"], 1440.0)

    def test_year_values_stop_at_the_current_month(self):
        values = committee.year_values(self.facts, 2026, sales_budget.BASIS_GROSS, TODAY)
        self.assertIsNotNone(values[0])
        self.assertIsNotNone(values[5])  # junho (em andamento, sem notas): zero, não vazio
        self.assertIsNone(values[6])
        self.assertIsNone(committee.year_values(self.facts, 2023, sales_budget.BASIS_GROSS, TODAY)[0])

    def test_drill_of_customer_indicators(self):
        result = committee.drill(self.facts, "perdidos", 2026, [5], sales_budget.BASIS_GROSS, lambda code: f"/dashes/cliente/{code}/")
        rows = result["sections"][0]["rows"]
        self.assertEqual([row["customer"] for row in rows], ["COOP ALFA"])
        self.assertEqual(rows[0]["last"], "Fev/2026")
        self.assertEqual(rows[0]["href"], "/dashes/cliente/100/")
        self.assertEqual(rows[0]["sub"], "2 códigos · Chapeco/SC")
        self.assertEqual(rows[0]["rep"], "Representante Um")
        react = committee.drill(self.facts, "reativacao", 2026, [5], sales_budget.BASIS_GROSS)
        self.assertEqual(react["sections"][0]["rows"][0]["gap"], 3)
        self.assertEqual(react["sections"][0]["rows"][0]["last_before"], "Jan/2026")
        accumulated = committee.drill(self.facts, "positivacao", 2026, [1, 2, 3, 4, 5], sales_budget.BASIS_GROSS)
        self.assertEqual(accumulated["summary"][0]["value"], "3")  # grupos distintos no período
        self.assertIn("ocorrências", accumulated["summary"][0]["note"])

    def test_drill_of_money_indicators_and_orders(self):
        result = committee.drill(self.facts, "faturamento", 2026, [1], sales_budget.BASIS_GROSS)
        self.assertEqual([section["key"] for section in result["sections"]], ["u", "f", "r", "clientes"])
        units = result["sections"][0]["rows"]
        self.assertEqual(units[0]["label"], "Matriz")
        self.assertEqual((units[0]["value"], units[0]["orders"], units[0]["customers"]), (1800.0, 3, 2))
        self.assertTrue(result["sections"][1]["rows"][0]["label"].endswith("(800007)"))
        orders = committee.drill(self.facts, "pedidos", 2026, [1, 2], sales_budget.BASIS_GROSS)
        self.assertEqual(len(orders["sections"][0]["rows"]), 4)
        ticket = committee.drill(self.facts, "ticket", 2026, [1], sales_budget.BASIS_GROSS)
        self.assertEqual(ticket["sections"][0]["key"], "pedidos")

    def test_composition_against_the_same_month_last_year(self):
        # Maio/2025: a COOP ALFA comprou 1.000 (representante Um); em maio/2026 não comprou nada.
        facts = committee.build_facts(LINES + [line(5, 50, 100, 90, 1000, 800, mes=datetime.datetime(2025, 5, 1))], CUSTOMERS)
        facts["start_mk"] = committee.month_key(2024, 1) - committee.LOOKBACK
        result = committee.composition(facts, 2026, 5, sales_budget.BASIS_GROSS, lambda code: f"/c/{code}/")
        self.assertEqual((result["label"], result["previous_label"]), ("Mai/2026", "Mai/2025"))
        self.assertEqual(set(result["indicators"]), set(committee.INDICATOR_BY_KEY))
        revenue = result["indicators"]["faturamento"]
        self.assertEqual(revenue["total"], {"now": 860.0, "before": 1000.0, "order_now": 0.0, "order_before": 0.0})
        self.assertEqual([dim["key"] for dim in revenue["dims"]], ["f", "r", "u", "c"])
        reps = {row["label"]: row for row in revenue["dims"][1]["rows"]}
        self.assertEqual((reps["Representante Um"]["now"], reps["Representante Um"]["before"], reps["Representante Um"]["delta"]), (440.0, 1000.0, -560.0))
        self.assertAlmostEqual(reps["Representante Um"]["share"], 440.0 / 860.0)
        self.assertIsNone(reps["Representante Dois"]["change"])  # sem base no ano anterior
        clients = revenue["dims"][3]["rows"]
        self.assertEqual(clients[0]["label"], "COOP ALFA")  # a maior mudança primeiro
        self.assertEqual((clients[0]["now"], clients[0]["delta"], clients[0]["root"], clients[0]["href"]), (0, -1000.0, "J11111111", "/c/100/"))
        self.assertEqual(clients[0]["sub"], "2 códigos · Chapeco/SC")
        # Perdidos: a COOP ALFA (última compra em fev) conta onde comprou pela última vez.
        lost = result["indicators"]["perdidos"]
        self.assertEqual(lost["total"]["now"], 1)
        self.assertEqual([(row["label"], row["now"]) for row in lost["dims"][0]["rows"]], [("Representante Um", 1)])
        buyers = {dim["key"]: dim for dim in result["indicators"]["positivacao"]["dims"]}
        self.assertEqual([row["now"] for row in buyers["f"]["rows"]], [2])
        # Positivação por cliente: perdidos primeiro, depois os ganhos; ganhos − perdidos = a diferença do mês (2 − 1).
        self.assertEqual(list(buyers), ["r", "u", "f", "c"])
        clients = buyers["c"]
        self.assertEqual(clients["summary"], {"perdido": 1, "ganho": 2, "manteve": 0})
        self.assertEqual([(row["label"], row["situation"]) for row in clients["rows"]],
                         [("COOP ALFA", "perdido"), ("BETA LTDA", "ganho"), ("JOAO PRODUTOR", "ganho")])
        self.assertEqual((clients["rows"][0]["value_now"], clients["rows"][0]["value_before"]), (0.0, 1000.0))
        self.assertEqual((clients["rows"][1]["value_now"], clients["rows"][1]["root"]), (440.0, "J22222222"))
        self.assertEqual(result["indicators"]["positivacao"]["total"], {"now": 2, "before": 1})
        self.assertIsNone(revenue["dims"][0]["summary"])
        price = result["indicators"]["preco"]
        self.assertTrue(price["ratio"])
        self.assertEqual(price["volume"], "kg")
        self.assertEqual(price["dims"][0]["rows"][0]["volume"], 70.0)
        json.dumps(result)

    def test_top_customers_and_customer_drill(self):
        top = committee.top_customers(self.facts, 2026, 5, sales_budget.BASIS_GROSS)
        self.assertEqual([row["name"] for row in top["rows"]], ["COOP ALFA", "BETA LTDA", "JOAO PRODUTOR"])
        self.assertEqual(top["rows"][0]["value"], 2400.0)
        self.assertEqual(top["rows"][0]["abc"], "A")
        self.assertTrue(top["rows"][1]["is_new"])
        self.assertAlmostEqual(sum(row["share"] for row in top["rows"]), 1.0)
        self.assertEqual(top["count"], 3)
        detail = committee.customer_drill(self.facts, "J11111111", 2026, 5, sales_budget.BASIS_GROSS, lambda code: f"/c/{code}/")
        self.assertEqual(detail["codes"], [100, 101])
        self.assertEqual([section["key"] for section in detail["sections"]], ["meses", "familias", "pedidos"])
        self.assertEqual(detail["sections"][0]["rows"][0]["value"], 1500.0)
        self.assertIsNone(committee.customer_drill(self.facts, "J99999999", 2026, 5, sales_budget.BASIS_GROSS))


class CommitteePanelDataTests(NamesMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.mocks = {}
        for value in ("load_facts", "erp_goals"):
            patcher = mock.patch.object(committee, value, side_effect=(fake_load) if value == "load_facts" else fake_goals)
            self.mocks[value] = patcher.start()
            self.addCleanup(patcher.stop)

    def test_rows_with_typed_goals_notes_and_counters(self):
        for month in range(1, 6):
            CommitteeValue.objects.create(year=2026, month=month, key="meta.positivacao", value=2)
            CommitteeValue.objects.create(year=2026, month=month, key="meta.pedidos", value=3)
        CommitteeAction.objects.create(number=1, committee_date=TODAY, subject="Peso", description="Revisar", responsible="Ana",
                                       deadline=datetime.date(2026, 6, 1), kind=CommitteeAction.KIND_DECISION)
        CommitteeNote.objects.create(year=2026, month=5, indicator="faturamento", text="Queda por férias coletivas", action_number=1)
        data = committee.panel_data(2026, 5, TODAY)
        rows = {row["key"]: row for row in data["rows"]}
        self.assertEqual(rows["faturamento"]["real"], 860.0)
        self.assertEqual(rows["faturamento"]["goal"], 2000.0)
        self.assertEqual(rows["faturamento"]["status"], "abaixo")
        self.assertEqual(rows["faturamento"]["note"]["text"], "Queda por férias coletivas")
        self.assertEqual(rows["positivacao"]["status"], "no_alvo")  # 2 grupos contra meta 2
        self.assertEqual(rows["pedidos"]["goal"], 3.0)
        self.assertAlmostEqual(rows["ticket"]["goal"], 2000.0 / 3)
        self.assertEqual(rows["preco"]["goal"], 2000.0 / 150.0)
        self.assertEqual(rows["novos"]["status"], "sem_meta")
        self.assertEqual(rows["faturamento"]["acc_real"], 1800.0 + 900.0 + 660.0 + 0 + 860.0)
        self.assertEqual(rows["faturamento"]["acc_goal"], 10000.0)
        self.assertEqual(rows["positivacao"]["acc_real"], (2 + 1 + 1 + 0 + 2) / 5)
        self.assertEqual(len(rows["faturamento"]["series"]["real"]), 12)
        self.assertEqual(data["counters"], {"decisions_open": 1, "overdue": 1, "open": 1})
        self.assertEqual(data["actions"][0]["number"], 1)
        self.assertFalse(data["running"])
        self.assertEqual(committee.panel_data(2026, 6, TODAY)["rows"][0]["status"], "andamento")

    def test_tolerance_comes_from_the_typed_value(self):
        # Fevereiro: 900 contra meta 950 (−5,3%) é "Abaixo" com 5% de tolerância e "Atenção" com 10%.
        self.mocks["erp_goals"].side_effect = lambda year, unit=None: {**fake_goals(), "faturamento": [950.0] * 12}
        rows = {row["key"]: row for row in committee.panel_data(2026, 2, TODAY)["rows"]}
        self.assertEqual(rows["faturamento"]["status"], "abaixo")
        CommitteeValue.objects.create(year=0, month=0, key=committee.TOLERANCE_KEY, value="0.10")
        data = committee.panel_data(2026, 2, TODAY)
        self.assertEqual(data["tolerance"], 0.10)
        rows = {row["key"]: row for row in data["rows"]}
        self.assertEqual(rows["faturamento"]["status"], "atencao")
        json.dumps(data)

    def test_ritual_shows_where_the_month_stands(self):
        # Maio: faturamento, peso, preço e novos (0 contra a meta digitada de 1) "Abaixo"; só o faturamento tem justificativa.
        CommitteeNote.objects.create(year=2026, month=5, indicator="faturamento", text="Férias coletivas")
        CommitteeValue.objects.create(year=2026, month=5, key="meta.novos", value=1)
        result = committee.ritual(committee.panel_data(2026, 5, TODAY))
        before, board = result["moments"]
        self.assertEqual([block["minutes"] for block in before["blocks"]], [10, 50, 20, 10])
        self.assertEqual((before["minutes"], board["minutes"]), (90, 90))
        self.assertEqual(before["blocks"][1]["status"]["text"], "4 abaixo da meta · 3 sem a justificativa obrigatória")
        self.assertEqual(before["blocks"][1]["target"], "aba:faturamento")
        self.assertEqual(before["blocks"][2]["status"], {"tone": "bad", "text": '4 indicadores "Abaixo" sem ação'})
        self.assertEqual(board["blocks"][2]["status"]["text"], "Faturamento, Peso, Clientes novos, Preço médio")
        goals = next(check for check in result["checks"] if check["title"] == "Metas")
        self.assertIn("1 de 5 com meta digitada", goals["now"])
        self.assertEqual(result["pending"], sum(1 for check in result["checks"] if check["tone"] != "good"))
        running = committee.ritual(committee.panel_data(2026, 6, TODAY))
        self.assertEqual(running["moments"][0]["blocks"][1]["status"]["text"], "mês em andamento: sem status")


class CommitteeManualDataTests(NamesMixin, TestCase):
    """O que não sai de consulta: metas digitadas (faturamento e peso só sem orçamento) e a Revisão Semanal."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        # Orçamento só de janeiro a junho: de julho em diante, faturamento e peso não têm meta de consulta.
        half = lambda year, unit=None: {**fake_goals(), "faturamento": [2000.0] * 6 + [None] * 6, "peso": [150.0] * 6 + [None] * 6}  # noqa: E731
        for name, side_effect in (("load_facts", fake_load), ("erp_goals", half)):
            patcher = mock.patch.object(committee, name, side_effect=side_effect)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_typed_revenue_goal_only_where_the_budget_has_none(self):
        CommitteeValue.objects.create(year=2026, month=1, key="meta.faturamento", value=999)   # ignorada: o orçamento tem janeiro
        CommitteeValue.objects.create(year=2026, month=7, key="meta.faturamento", value=2500)
        CommitteeValue.objects.create(year=2026, month=7, key="meta.peso", value=200)
        detail = committee.goal_detail(2026)
        self.assertEqual((detail["goals"]["faturamento"][0], detail["goals"]["faturamento"][6], detail["goals"]["faturamento"][7]), (2000.0, 2500.0, None))
        self.assertEqual(detail["origin"]["faturamento"][:8], ["orcamento"] * 6 + ["manual", None])
        self.assertEqual(detail["goals"]["preco"][6], 2500.0 / 200.0)
        self.assertEqual(detail["origin"]["preco"][6], "calculada")
        manual = committee.manual_payload(2026, detail)
        self.assertEqual(manual["goals"]["faturamento"]["locked"], [True] * 6 + [False] * 6)
        self.assertEqual(manual["goals"]["faturamento"]["values"][6], 2500.0)
        self.assertEqual(manual["goals"]["positivacao"]["locked"], [False] * 12)
        self.assertEqual(set(manual["weekly"]), {"oportunidades", "pedidos_risco"})
        rows = {row["key"]: row for row in committee.panel_data(2026, 7, datetime.date(2026, 8, 10))["rows"]}
        self.assertEqual((rows["faturamento"]["goal"], rows["faturamento"]["goal_origin"][6]), (2500.0, "manual"))
        self.assertTrue(rows["faturamento"]["manual_goal"])
        self.assertFalse(rows["ticket"]["manual_goal"])

    def test_current_month_uses_the_weekly_numbers(self):
        payload = {"basis": sales_budget.BASIS_GROSS, "billing": [{"m": 6, "n": 100.0, "t": 80.0, "k": 10.0}],
                   "orders": [{"mk": committee.month_key(2026, 5), "late": True, "v": 300.0, "k": 30.0, "o": "1-1-9"}],
                   "goals": {"units": []}, "business": [{"m": 6, "total": 20, "elapsed": 10}]}
        CommitteeValue.objects.create(year=2026, month=6, key=committee.RISK_KEY, value=1200, note="Revisão Semanal de 01/06")
        CommitteeValue.objects.create(year=2026, month=6, key="meta.faturamento", value=5000)
        with mock.patch.object(budget_panel, "budget_payload", return_value=payload):
            current = committee.current_month_summary(TODAY)
        self.assertEqual((current["risk_value"], current["risk_note"], current["late_value"]), (1200.0, "Revisão Semanal de 01/06", 300.0))
        self.assertIsNone(current["opportunities"])
        self.assertEqual((current["goal_value"], current["goal_manual"]), (5000.0, True))  # sem meta no orçamento em junho
        self.assertEqual((current["year"], current["month"]), (2026, 6))
        check = committee.weekly_check(current)
        self.assertEqual(check["tone"], "warn")
        self.assertIn("falta preencher oportunidades", check["now"])
        self.assertEqual(committee.weekly_check({**current, "opportunities": 10.0})["tone"], "good")
        self.assertEqual(committee.weekly_check(None)["tone"], "warn")


# ---------------------------------------------------------------------------
# Filtro de filial (unidade do orçamento)
# ---------------------------------------------------------------------------

# Serafina (unidade 4 do orçamento): itens com a filial de produção 4. O grupo ALFA (cliente da empresa desde 2025)
# compra dela em abril; o João, em maio.
SERAFINA_LINES = [line(4, 12, 100, 10, 120, 96, filial_producao=4), line(5, 10, 300, 25, 250, 200, filial_producao=4)]
BRANCH_GOALS = {
    "units": {**{(1, 1, "FILME", month): {"value": Decimal(2000), "kg": Decimal(150)} for month in range(1, 13)},
              **{(1, 4, "FILME", month): {"value": Decimal(300), "kg": Decimal(30)} for month in range(1, 13)},
              **{(2, 4, "FILME", month): {"value": Decimal(999), "kg": Decimal(99)} for month in range(1, 13)}},
    "basis": sales_budget.BASIS_GROSS, "sources": {"units": "orcamento"},
}


def branch_facts():
    facts = committee.build_facts(LINES + SERAFINA_LINES, CUSTOMERS)
    facts["start_mk"] = committee.month_key(2024, 1) - committee.LOOKBACK
    facts["loaded_at"] = "10:00:00"
    return facts


class CommitteeBranchTests(NamesMixin, TestCase):
    """Filtro de filial: só as notas da unidade do orçamento, contra a meta dela; justificativas, metas digitadas e o
    fechamento são da empresa toda."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        for target, name, kwargs in (
            (committee, "load_facts", {"side_effect": lambda year, today, unit=None: branch_facts() if unit is None else committee.unit_facts(branch_facts(), unit)}),
            (sales_budget, "year_goals", {"return_value": BRANCH_GOALS}),
            (committee, "current_month_summary", {"return_value": CURRENT}),
        ):
            patcher = mock.patch.object(target, name, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(budget_panel, "invoice_detail", return_value=[])
        self.invoices = patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = User.objects.create_user(username="filial", password="x", userId="filial", email="f@example.com", is_system_admin=True)
        self.client.force_login(self.admin)
        session = self.client.session
        session["dashes_authenticated"] = True
        session.save()

    def test_branch_is_a_budget_unit_and_unknown_means_the_whole_company(self):
        self.assertEqual(committee.parse_branch("4"), 4)
        self.assertEqual(committee.parse_branch(7), 7)
        for value in ("", None, "6", "99", "x", "-1", "4.0"):
            self.assertIsNone(committee.parse_branch(value), value)
        self.assertEqual([name for _code, name in committee.BRANCHES], ["Matriz", "Ráfia", "Big Bag", "Serafina", "Adesivado", "São Paulo"])
        self.assertEqual(committee.branch_json(4), {"code": 4, "name": "Serafina"})
        self.assertIsNone(committee.branch_json(None))

    def test_unit_facts_keep_only_the_branch_lines(self):
        facts = branch_facts()
        serafina = committee.unit_facts(facts, 4)
        self.assertEqual({item[4] for item in serafina["lines"]}, {4})
        may, april = committee.month_key(2026, 5), committee.month_key(2026, 4)
        values = committee.indicator_values(committee.month_metrics(serafina, may), sales_budget.BASIS_GROSS)
        self.assertEqual((values["faturamento"], values["peso"], values["positivacao"], values["pedidos"]), (250.0, 25.0, 1, 1))
        # O total continua com tudo; a Matriz fica sem a Serafina.
        total = committee.indicator_values(committee.month_metrics(facts, may), sales_budget.BASIS_GROSS)
        matriz = committee.indicator_values(committee.month_metrics(committee.unit_facts(facts, 1), may), sales_budget.BASIS_GROSS)
        self.assertEqual((total["faturamento"], matriz["faturamento"]), (1110.0, 860.0))
        # ALFA compra da Serafina em abril: não é novo (cliente da empresa desde 2025), é reativação na filial.
        metrics = committee.month_metrics(serafina, april)
        self.assertEqual((metrics["new"], metrics["react"]), (set(), {"J11111111"}))
        # O total não muda com a filial calculada à parte (os fatos da empresa ficam como estavam).
        self.assertEqual(len(facts["lines"]), len(LINES) + len(SERAFINA_LINES) - 2)

    def test_panel_data_of_a_branch_uses_its_budget_and_hides_the_notes(self):
        CommitteeNote.objects.create(year=2026, month=5, indicator="faturamento", text="Explica o total")
        CommitteeNote.objects.create(year=2026, month=5, indicator="faturamento", dimension="u", item="4", item_label="Serafina", text="Da unidade")
        CommitteeValue.objects.create(year=2026, month=5, key="meta.positivacao", value=2)
        CommitteeValue.objects.create(year=2026, month=5, key="meta.pedidos", value=3)
        company = {row["key"]: row for row in committee.panel_data(2026, 5, TODAY)["rows"]}
        self.assertEqual((company["faturamento"]["real"], company["faturamento"]["goal"]), (1110.0, 2300.0))  # empresa 2 fica fora
        self.assertEqual((company["positivacao"]["goal"], company["faturamento"]["note"]["text"]), (2.0, "Explica o total"))
        data = committee.panel_data(2026, 5, TODAY, 4)
        rows = {row["key"]: row for row in data["rows"]}
        self.assertEqual(data["branch"], {"code": 4, "name": "Serafina"})
        self.assertEqual((rows["faturamento"]["real"], rows["faturamento"]["goal"], rows["faturamento"]["status"]), (250.0, 300.0, "abaixo"))
        self.assertEqual(rows["preco"]["goal"], 10.0)  # R$ 300 ÷ 30 kg
        self.assertEqual(rows["faturamento"]["series"]["real"][3], 120.0)  # abril
        # Metas digitadas, justificativas e a obrigação de justificar são do total da empresa.
        self.assertIsNone(rows["positivacao"]["goal"])
        self.assertIsNone(rows["ticket"]["goal"])
        self.assertEqual(rows["positivacao"]["status"], "sem_meta")
        self.assertEqual(rows["faturamento"]["note"]["text"], "")
        self.assertFalse(any(row["note_required"] for row in data["rows"]))
        self.assertEqual(data["group_notes"], [])
        json.dumps(data)

    def test_closed_month_keeps_each_branch_snapshot(self):
        CommitteeMonthClose.objects.create(year=2026, month=5, snapshot={
            "rows": {"faturamento": {"real": 9999.0, "goal": 1.0, "previous": None, "status": "no_alvo"}},
            "units": {"4": {"rows": {"faturamento": {"real": 111.0, "goal": 222.0, "previous": 5.0, "status": "abaixo"}}}}})
        revenue = next(row for row in committee.panel_data(2026, 5, TODAY, 4)["rows"] if row["key"] == "faturamento")
        self.assertEqual((revenue["real"], revenue["goal"], revenue["previous"], revenue["status"]), (111.0, 222.0, 5.0, "abaixo"))
        # Sem a foto da filial (fechamento de antes do filtro), a filial mostra o ERP.
        matriz = next(row for row in committee.panel_data(2026, 5, TODAY, 1)["rows"] if row["key"] == "faturamento")
        self.assertEqual(matriz["real"], 860.0)
        self.assertEqual(committee.close_rows(None, 4), {})

    def test_pages_filter_by_branch(self):
        panel = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5&filial=4")
        self.assertEqual(panel.status_code, 200)
        self.assertContains(panel, 'class="cm-branch-tag" data-branch="4"')
        self.assertContains(panel, "<strong>Filial Serafina</strong>")
        for code, _name in committee.BRANCHES:
            self.assertContains(panel, f'data-branch="{code}"')
        self.assertContains(panel, 'data-branch="todas"')
        self.assertContains(panel, 'data-help="filial"')
        self.assertContains(panel, "<h4>Filtro de filial</h4>", html=False)
        self.assertNotContains(panel, 'id="cmCloseMonth"')  # o fechamento é do total
        config = panel.context["page_config"]
        self.assertEqual((config["branch"], config["can_edit"]), ({"code": 4, "name": "Serafina"}, False))
        self.assertEqual(panel.context["data"]["rows"][0]["real"], 250.0)
        # Mês, ano e as telas com o filtro mantêm a filial; Ações, Metas e Ata são da empresa toda.
        self.assertTrue(all(chip["url"].endswith("&filial=4") for chip in panel.context["month_chips"]))
        self.assertContains(panel, "?ano=2026&amp;filial=4")
        nav = {item["key"]: item["url"] for item in panel.context["nav"]}
        self.assertTrue(nav["top"].endswith("&filial=4"))
        self.assertNotIn("filial", nav["minutes"] + nav["goals"] + nav["actions"])
        chips = {chip["label"]: chip for chip in panel.context["branch_chips"]}
        self.assertTrue(chips["Serafina"]["active"])
        self.assertEqual(chips["Todas"]["url"], reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        # O fechamento olha a empresa: em maio faltam as justificativas obrigatórias do total.
        self.assertFalse(panel.context["close"]["can_close"])
        # Filial desconhecida: a empresa toda.
        whole = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5&filial=99")
        self.assertIsNone(whole.context["branch"])
        self.assertEqual(whole.context["data"]["rows"][0]["real"], 1110.0)
        self.assertNotContains(whole, "cm-branch-tag")
        self.assertTrue(whole.context["page_config"]["can_edit"])
        # Expandir dados com as notas fiscais da filial, e "O que explica o mês" sem a divisão por unidade.
        detail = self.client.get(reverse("dashesCommitteeDetail") + "?indicador=faturamento&ano=2026&mes=5&filial=4")
        self.assertEqual(detail.status_code, 200)
        self.assertTrue(detail.json()["title"].endswith(" · filial Serafina"), detail.json()["title"])
        self.assertEqual(self.invoices.call_args.args[2], [4])
        composition = self.client.get(reverse("dashesCommitteeDetail") + "?composicao=1&ano=2026&mes=5&filial=4").json()
        self.assertNotIn("u", [dim["key"] for dim in composition["indicators"]["faturamento"]["dims"]])
        self.assertEqual(composition["indicators"]["faturamento"]["total"]["now"], 250.0)
        # Top 100 da filial.
        top = self.client.get(reverse("dashesCommitteeTopCustomers") + "?ano=2026&mes=5&filial=4")
        self.assertContains(top, "na filial Serafina")
        self.assertEqual([row["name"] for row in top.context["top_payload"]], ["JOAO PRODUTOR", "COOP ALFA"])
        self.assertEqual(top.context["page_config"]["branch"], {"code": 4, "name": "Serafina"})


# ---------------------------------------------------------------------------
# Telas
# ---------------------------------------------------------------------------

CURRENT = {
    "month_label": "junho de 2026", "billed_value": 100.0, "billed_kg": 10.0, "projection_value": 2100.0, "projection_kg": 160.0,
    "goal_value": 2000.0, "goal_kg": 150.0, "projection_ratio": 1.05, "pace": 0.5, "late_value": 50.0, "late_kg": 5.0, "late_orders": 1,
    "opportunities": None, "opportunities_note": "", "basis_label": "com impostos",
}


class CommitteePagesTests(NamesMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.patches = {}
        for name, kwargs in (
            ("load_facts", {"side_effect": fake_load}),
            ("erp_goals", {"side_effect": fake_goals}),
            ("current_month_summary", {"return_value": CURRENT}),
        ):
            patcher = mock.patch.object(committee, name, **kwargs)
            self.patches[name] = patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(budget_panel, "invoice_detail", return_value=[])
        self.invoices = patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = User.objects.create_user(username="comite", password="x", userId="comite", email="c@example.com", is_system_admin=True)
        self.login(self.admin)

    def login(self, user):
        self.client.force_login(user)
        session = self.client.session
        session["dashes_authenticated"] = True
        session.save()

    def post(self, name, payload):
        return self.client.post(reverse(name), data=json.dumps(payload), content_type="application/json")

    def test_dashboard_is_in_the_catalog_and_the_menu(self):
        dashboard = Dashboard.objects.get(slug="commercial-committee")
        self.assertEqual((dashboard.name, dashboard.url_name, dashboard.is_active), ("Comitê Comercial", "dashesCommitteePanel", True))
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertEqual(response.status_code, 200)
        for url_name in ("dashesCommitteePanel", "dashesCommitteeActions", "dashesCommitteeTopCustomers", "dashesCommitteeGoals"):
            self.assertContains(response, f'href="{reverse(url_name)}"')
        self.assertContains(response, 'class="mx-tab is-active" href="/dashes/comite/"', html=False)

    def test_panel_renders_with_the_data(self):
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Comitê Comercial · Painel")
        self.assertContains(response, 'id="cmData"')
        self.assertContains(response, "committee.js")
        self.assertContains(response, "committee.css")
        payload = response.context["panel_payload"]
        self.assertEqual((payload["year"], payload["month"]), (2026, 5))
        self.assertEqual(len(payload["rows"]), 9)
        self.assertEqual(response.context["tolerance_label"], "5%")
        # Rodapé "Como os números são calculados", por assunto, com a tolerância e a base do faturamento da tela.
        self.assertContains(response, 'id="cmCalcNotes"')
        for title in ("De onde vêm os números", "Clientes", "Status, acumulado e comparações", "Metas", "Mês corrente",
                      "O que explica o mês (aba de cada indicador)", "Fechamento do mês", "Evolução dos indicadores (gráfico de linhas do Painel)",
                      "Gráfico e Top 100"):
            self.assertContains(response, f"<h4>{title}</h4>", html=False)
        self.assertContains(response, "inclusive, hoje 5%")
        # Gráfico de linhas "Evolução dos indicadores": logo abaixo dos cards de status, antes da tabela dos 9 indicadores,
        # com o "?"; as linhas saem das séries de cada indicador (real, 2 anos antes e meta, mês a mês).
        html = response.content.decode()
        self.assertLess(html.index('id="cmStatusTiles"'), html.index('id="cmTrend"'))
        self.assertLess(html.index('id="cmTrend"'), html.index('id="cmIndicators"'))
        self.assertContains(response, 'data-help="trend"')
        for row in payload["rows"]:
            self.assertEqual(set(row["series"]), {"real", "previous", "previous2", "goal"})
            self.assertTrue(all(len(values) == 12 for values in row["series"].values()))

    def test_panel_has_the_spreadsheet_tabs(self):
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertContains(response, 'role="tablist"')
        self.assertContains(response, 'data-cm-sheet="', count=12)  # painel, 9 indicadores, dados e roteiro
        self.assertEqual([sheet["key"] for sheet in response.context["sheets"]], ["painel", *committee.INDICATOR_BY_KEY, "dados", "roteiro"])
        self.assertContains(response, 'id="cmTab-faturamento"')
        self.assertContains(response, '<i class="cm-dot is-abaixo" aria-hidden="true"></i><span>Faturamento</span>', html=False)
        self.assertContains(response, '<span>Clientes perdidos</span>', html=False)
        for panel in ('id="cmSheet-painel"', 'id="cmSheetIndicator"', 'id="cmSheet-dados"', 'id="cmSheet-roteiro"', 'id="cmDetailChart"', 'id="cmComposition"', 'id="cmDataGrid"'):
            self.assertContains(response, panel)
        self.assertContains(response, "Momento 1 · Pré-comitê com os supervisores")
        self.assertContains(response, "A validar antes da 1ª edição")
        ritual = response.context["ritual"]
        first = ritual["moments"][0]["blocks"]
        self.assertEqual(first[0]["href"], reverse("dashesCommitteeActions"))
        self.assertEqual((first[1]["href"], first[1]["tab"]), ("#aba=faturamento", "faturamento"))
        self.assertContains(response, 'href="#aba=faturamento" data-cm-open="faturamento"', html=False)
        goals = next(check for check in ritual["checks"] if check["title"] == "Metas")
        self.assertEqual(goals["href"], reverse("dashesCommitteeGoals") + "?ano=2026")
        self.assertEqual(response.context["page_config"]["goals_url"], reverse("dashesCommitteeGoals") + "?ano=2026")

    def test_composition_endpoint(self):
        data = self.client.get(reverse("dashesCommitteeDetail") + "?composicao=1&ano=2026&mes=5").json()
        self.assertEqual(data["label"], "Mai/2026")
        self.assertEqual(set(data["indicators"]), set(committee.INDICATOR_BY_KEY))
        self.assertEqual(data["indicators"]["faturamento"]["total"]["now"], 860.0)
        clients = next(dim for dim in data["indicators"]["faturamento"]["dims"] if dim["key"] == "c")
        self.assertTrue(clients["rows"][0]["href"].startswith("/"))
        self.invoices.assert_not_called()  # a composição não lê as notas
        self.patches["load_facts"].side_effect = RuntimeError("ORA-03113")
        self.assertEqual(self.client.get(reverse("dashesCommitteeDetail") + "?composicao=1&ano=2026&mes=5").status_code, 502)

    def test_month_defaults_and_json(self):
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=1999&mes=99")
        self.assertEqual(response.context["year"], datetime.date.today().year)
        data = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5&formato=json").json()
        self.assertEqual(data["month"], 5)
        self.assertEqual(data["current"]["projection_ratio"], 1.05)

    def test_erp_failure_is_shown(self):
        self.patches["load_facts"].side_effect = RuntimeError("ORA-12541")
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertContains(response, "Não foi possível consultar o ERP Senior: ORA-12541")
        self.assertNotContains(response, "committee.js")
        self.assertEqual(self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5&formato=json").status_code, 502)

    def test_access(self):
        self.client.logout()
        response = self.client.get(reverse("dashesCommitteePanel"))
        self.assertEqual(response.status_code, 302)
        user = User.objects.create_user(username="vend4", password="x", userId="vend4", email="v4@example.com")
        self.login(user)
        for name in ("dashesCommitteePanel", "dashesCommitteeActions", "dashesCommitteeTopCustomers", "dashesCommitteeGoals", "dashesCommitteeDetail",
                     "dashesCommitteeMinutes"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.post("dashesCommitteeActionSave", {}).status_code, 403)
        DashboardAccess.objects.create(user=user, dashboard=Dashboard.objects.get(slug="commercial-committee"))
        self.assertEqual(self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5").status_code, 200)

    def test_detail_endpoint(self):
        data = self.client.get(reverse("dashesCommitteeDetail") + "?indicador=faturamento&ano=2026&mes=1").json()
        self.assertEqual(data["title"], "Faturamento (R$) · janeiro de 2026")
        self.assertEqual(data["sections"][-1]["key"], "notas")
        self.invoices.assert_called_with(2026, [1], [], [], [], [], net=False)
        data = self.client.get(reverse("dashesCommitteeDetail") + "?indicador=novos&ano=2026&mes=3&acumulado=1").json()
        self.assertEqual(data["title"], "Clientes novos · Jan a Mar de 2026")
        data = self.client.get(reverse("dashesCommitteeDetail") + "?grupo=J11111111&ano=2026&mes=5").json()
        self.assertEqual(data["title"], "COOP ALFA")
        self.assertNotIn("codes", data)
        self.invoices.assert_called_with(2026, [5], [], [], [], [100, 101], net=False)
        self.assertEqual(self.client.get(reverse("dashesCommitteeDetail") + "?indicador=xx&ano=2026&mes=5").status_code, 400)
        self.assertEqual(self.client.get(reverse("dashesCommitteeDetail") + "?indicador=peso&ano=1990&mes=5").status_code, 400)
        self.assertEqual(self.client.get(reverse("dashesCommitteeDetail") + "?grupo=J00&ano=2026&mes=5").status_code, 404)
        self.patches["load_facts"].side_effect = RuntimeError("ORA-03113")
        self.assertEqual(self.client.get(reverse("dashesCommitteeDetail") + "?indicador=peso&ano=2026&mes=5").status_code, 502)

    def test_note_save(self):
        response = self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": "  Parada da extrusora 3  ", "acao": ""})
        self.assertEqual(response.status_code, 200)
        note = CommitteeNote.objects.get(year=2026, month=5, indicator="peso")
        self.assertEqual((note.text, note.action_number, note.updated_by), ("Parada da extrusora 3", None, self.admin))
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": "x", "acao": 7}).status_code, 400)
        CommitteeAction.objects.create(number=7, committee_date=TODAY, subject="Peso", description="Revisar", responsible="Ana", deadline=TODAY)
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": "Revisado", "acao": "7"}).status_code, 200)
        self.assertEqual(CommitteeNote.objects.get(indicator="peso").action_number, 7)
        self.assertEqual(CommitteeNote.objects.count(), 1)
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 13, "indicador": "peso"}).status_code, 400)
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "lucro"}).status_code, 400)
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": "x" * 4001}).status_code, 400)
        self.assertEqual(self.client.get(reverse("dashesCommitteeNoteSave")).status_code, 405)

    def action(self, **values):
        payload = {"data_comite": "2026-06-10", "tipo": "plano", "origem": "indicador", "indicador": "peso", "assunto": "Peso abaixo",
                   "descricao": "Revisar a carteira", "responsavel": "Ana", "diretoria": "comercial", "prazo": "30/06/2026", "status": "aberto", "resultado": ""}
        payload.update(values)
        return self.post("dashesCommitteeActionSave", payload)

    def test_actions_numbering_edit_and_validation(self):
        first = self.action().json()["action"]
        second = self.action(tipo="decisao", assunto="Preço", prazo="2026-05-01").json()["action"]
        self.assertEqual((first["number"], second["number"]), (1, 2))
        self.assertEqual(second["kind_label"], "Decisão da Diretoria")
        self.assertEqual(CommitteeAction.objects.get(number=1).created_by, self.admin)
        errors = self.action(numero=1, status="concluido").json()["error"]
        self.assertIn("escreva o resultado", errors)
        done = self.action(numero=1, status="concluido", resultado="Carteira revisada").json()["action"]
        self.assertEqual(done["status_label"], "Concluído")
        self.assertIsNotNone(CommitteeAction.objects.get(number=1).completed_at)
        self.assertEqual(self.action(numero=1, status="andamento", resultado="").status_code, 200)
        self.assertIsNone(CommitteeAction.objects.get(number=1).completed_at)
        missing = self.action(assunto="", responsavel="", prazo="", tipo="x").json()["error"]
        for text in ("Informe o assunto.", "Informe o responsável.", "Informe o prazo.", "Escolha o tipo."):
            self.assertIn(text, missing)
        self.assertEqual(self.action(prazo="31-06").status_code, 400)
        self.assertEqual(self.action(numero=99).status_code, 404)
        page = self.client.get(reverse("dashesCommitteeActions") + "?assunto=Peso%20·%20Mai/2026&indicador=peso")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["page_config"]["prefill"], {"subject": "Peso · Mai/2026", "indicator": "peso"})
        listed = self.client.get(reverse("dashesCommitteeActions") + "?formato=json").json()["actions"]
        self.assertEqual([item["number"] for item in listed], [2, 1])
        self.assertTrue(listed[0]["overdue"] is (datetime.date(2026, 5, 1) < datetime.date.today()))

    def test_top_customers_page(self):
        response = self.client.get(reverse("dashesCommitteeTopCustomers") + "?ano=2026&mes=5")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Top 100 clientes")
        rows = response.context["top_payload"]
        self.assertEqual(rows[0]["href"], reverse("dashesCustomerProfilePage", args=[100]))
        self.assertNotIn("rows", response.context["top_summary"])
        data = self.client.get(reverse("dashesCommitteeTopCustomers") + "?ano=2026&mes=5&formato=json").json()
        self.assertEqual(data["count"], 3)

    def test_fill_button_saves_only_the_months_sent(self):
        CommitteeValue.objects.create(year=2026, month=5, key=committee.OPPORTUNITIES_KEY, value=10)
        result = self.post("dashesCommitteeGoalsSave", {"ano": 2026, "oportunidades": {"6": "1.500.000"}, "notas": {"oportunidades": " Revisão Semanal de 01/06 "}})
        self.assertEqual(result.json()["changed"], 1)
        saved = CommitteeValue.objects.get(year=2026, month=6, key=committee.OPPORTUNITIES_KEY)
        self.assertEqual((float(saved.value), saved.note, saved.updated_by), (1500000.0, "Revisão Semanal de 01/06", self.admin))
        self.assertTrue(CommitteeValue.objects.filter(year=2026, month=5, key=committee.OPPORTUNITIES_KEY).exists())  # maio intocado
        # Só a observação mudou: conta como alteração.
        self.assertEqual(self.post("dashesCommitteeGoalsSave", {"ano": 2026, "oportunidades": {"6": "1500000"}, "notas": {"oportunidades": "Revisão de 08/06"}}).json()["changed"], 1)
        self.assertEqual(CommitteeValue.objects.get(year=2026, month=6, key=committee.OPPORTUNITIES_KEY).note, "Revisão de 08/06")
        self.post("dashesCommitteeGoalsSave", {"ano": 2026, "pedidos_risco": {"6": "250.000,50"}, "metas": {"pedidos": {"6": "800"}, "faturamento": {"7": "3.000.000"}}})
        self.assertEqual(float(CommitteeValue.objects.get(year=2026, month=6, key=committee.RISK_KEY).value), 250000.5)
        self.assertEqual(float(CommitteeValue.objects.get(year=2026, month=6, key="meta.pedidos").value), 800.0)
        self.assertEqual(float(CommitteeValue.objects.get(year=2026, month=7, key="meta.faturamento").value), 3000000.0)
        self.post("dashesCommitteeGoalsSave", {"ano": 2026, "pedidos_risco": {"6": ""}})
        self.assertFalse(CommitteeValue.objects.filter(key=committee.RISK_KEY).exists())
        for payload in ({"ano": 2026, "metas": {"ticket": {"6": "10"}}}, {"ano": 2026, "oportunidades": {"13": "1"}},
                        {"ano": 2026, "oportunidades": "1"}, {"ano": 2026, "notas": {"oportunidades": "x" * 201}}, {"ano": 2026, "notas": {"lucro": "x"}},
                        {"ano": 2026, "metas": ["1"]}):
            self.assertEqual(self.post("dashesCommitteeGoalsSave", payload).status_code, 400, payload)

    def test_minutes_page(self):
        meeting = datetime.date(2026, 6, 10)
        CommitteeAction.objects.create(number=1, committee_date=datetime.date(2026, 5, 8), subject="Peso", description="Revisar carteira", responsible="Ana",
                                       deadline=datetime.date(2026, 5, 30))
        CommitteeAction.objects.create(number=2, committee_date=meeting, subject="Preço", description="Decidir reajuste", responsible="Diretoria",
                                       deadline=datetime.date(2026, 7, 1), kind=CommitteeAction.KIND_DECISION)
        CommitteeAction.objects.create(number=3, committee_date=datetime.date(2026, 4, 9), subject="Antiga", description="x", responsible="Rui",
                                       deadline=datetime.date(2026, 4, 30), status=CommitteeAction.STATUS_DONE, result="Feito")
        CommitteeNote.objects.create(year=2026, month=5, indicator="faturamento", text="Férias coletivas", action_number=1)
        url = reverse("dashesCommitteeMinutes")
        response = self.client.get(f"{url}?ano=2026&mes=5&data=2026-06-10")
        self.assertEqual(response.status_code, 200)
        # "?" com a conta nas colunas calculadas da ata; o status usa a tolerância da tela.
        for key in ("real_mes", "meta_mes", "rm", "real_acum", "rm_acum", "status"):
            self.assertContains(response, f'data-help="{key}"', count=1)
        self.assertEqual(response.context["page_config"]["tolerance"], 0.05)
        minutes = response.context["minutes"]
        self.assertEqual(minutes["meeting"], meeting)
        self.assertEqual([item["number"] for item in minutes["decided"]], [2])
        self.assertEqual([item["number"] for item in minutes["decisions"]], [2])
        self.assertEqual([item["number"] for item in minutes["pending"]], [1])  # a concluída não é pendência
        self.assertEqual(minutes["pending"][0]["deadline_br"], "30/05/2026")
        deviation = next(row for row in minutes["deviations"] if row["key"] == "faturamento")
        self.assertEqual((deviation["note"], deviation["action"]["number"]), ("Férias coletivas", 1))
        self.assertEqual(deviation["real"], "R$ 860")
        self.assertEqual(len(minutes["rows"]), 9)
        self.assertEqual(len(minutes["current"]), 3)  # mês corrente: projeção, pedidos em risco e oportunidades
        self.assertEqual([row["key"] for row in minutes["missing_notes"]], ["peso", "preco"])  # faturamento já foi justificado
        for text in ("Ata do comitê", "Reunião de 10/06/2026", "1. Resultado do mês", "2. Desvios, planos e destaques", "3. Decisões e ações desta reunião",
                     "Falta a justificativa obrigatória (abaixo da meta): Peso (t), Preço médio (R$/kg)",
                     "4. Pendências de comitês anteriores", "Decidir reajuste", "Imprimir ou salvar PDF"):
            self.assertContains(response, text)
        self.assertContains(response, f'href="{url}?ano=2026&amp;mes=6&amp;data=2026-06-10"', html=False)  # o mês mantém a reunião
        self.assertContains(response, f'href="{url}"', html=False)  # menu lateral
        self.assertEqual(self.client.get(f"{url}?ano=2026&mes=5&data=31-02").context["meeting"], datetime.date.today())
        # Participantes e observações da ata: a mesma gravação das justificativas, com o "indicador" da ata.
        saved = self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "ata", "texto": "Ana, Rui e Diretoria", "acao": 9})
        self.assertEqual(saved.status_code, 200)
        note = CommitteeNote.objects.get(year=2026, month=5, indicator=committee.MINUTES_KEY)
        self.assertEqual((note.text, note.action_number), ("Ana, Rui e Diretoria", None))
        self.assertContains(self.client.get(f"{url}?ano=2026&mes=5&data=2026-06-10"), "Ana, Rui e Diretoria")
        self.patches["load_facts"].side_effect = RuntimeError("ORA-12541")
        self.assertContains(self.client.get(f"{url}?ano=2026&mes=5"), "Não foi possível montar a ata.")

    def test_justification_required_only_below_goal(self):
        # Maio: faturamento, peso e preço "Abaixo"; positivação no alvo (2 contra a meta de 2); novos sem meta.
        CommitteeValue.objects.create(year=2026, month=5, key="meta.positivacao", value=2)
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        rows = {row["key"]: row for row in response.context["panel_payload"]["rows"]}
        self.assertEqual((rows["faturamento"]["note_required"], rows["positivacao"]["note_required"], rows["novos"]["note_required"]), (True, False, False))
        sheets = {sheet["key"]: sheet for sheet in response.context["sheets"]}
        self.assertTrue(sheets["faturamento"]["pending"])
        self.assertFalse(sheets["positivacao"]["pending"])
        self.assertContains(response, 'title="Falta a justificativa obrigatória">!</span>', count=3, html=False)
        # Abaixo da meta: não grava vazia.
        refused = self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "faturamento", "texto": "  ", "acao": ""})
        self.assertEqual(refused.status_code, 400)
        self.assertIn("A justificativa é obrigatória", refused.json()["error"])
        self.assertFalse(CommitteeNote.objects.filter(indicator="faturamento").exists())
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "faturamento", "texto": "Férias coletivas"}).status_code, 200)
        # No alvo ou sem meta: opcional (com texto ou vazia).
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "positivacao", "texto": "Campanha de reativação"}).status_code, 200)
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "positivacao", "texto": ""}).status_code, 200)
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "novos", "texto": ""}).status_code, 200)
        self.assertFalse(self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5").context["sheets"][1]["pending"])
        # Sem o ERP não há status: a tela cobra, o servidor não bloqueia.
        self.patches["load_facts"].side_effect = RuntimeError("ORA-12541")
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": ""}).status_code, 200)

    def test_goals_and_data_need_the_edit_permission(self):
        user = User.objects.create_user(username="super5", password="x", userId="super5", email="s5@example.com")
        DashboardAccess.objects.create(user=user, dashboard=Dashboard.objects.get(slug="commercial-committee"))
        self.login(user)
        payload = {"ano": 2026, "metas": {"positivacao": {"5": "180"}}, "oportunidades": {"6": "1000"}, "tolerancia": "10"}
        refused = self.post("dashesCommitteeGoalsSave", payload)
        self.assertEqual(refused.status_code, 403)
        self.assertIn("Editar metas e dados do comitê", refused.json()["error"])
        self.assertFalse(CommitteeValue.objects.exists())
        panel = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertFalse(panel.context["page_config"]["can_edit"])
        goals = self.client.get(reverse("dashesCommitteeGoals") + "?ano=2026")
        self.assertFalse(goals.context["page_config"]["can_edit"])
        self.assertContains(goals, "Somente leitura.")
        self.assertNotContains(goals, 'id="cmGoalsSave"')
        # Justificativas continuam liberadas para quem acessa o comitê.
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "novos", "texto": "Sem campanha no mês"}).status_code, 200)
        user.can_edit_committee = True
        user.save(update_fields=["can_edit_committee"])
        self.assertEqual(self.post("dashesCommitteeGoalsSave", payload).status_code, 200)
        self.assertEqual(CommitteeValue.objects.filter(key="meta.positivacao").count(), 1)
        self.assertTrue(self.client.get(reverse("dashesCommitteeGoals") + "?ano=2026").context["page_config"]["can_edit"])
        self.login(self.admin)  # administrador sempre pode
        self.assertTrue(self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5").context["page_config"]["can_edit"])

    def test_justification_and_action_saved_together(self):
        plan = {"tipo": "plano", "descricao": "Revisar a carteira de bobina mono", "responsavel": "Ana", "diretoria": "comercial",
                "prazo": "2026-06-30", "status": "aberto", "resultado": ""}
        saved = self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": "Parada da extrusora 3", "plano": plan}).json()
        self.assertEqual((saved["note"]["action"], saved["action"]["number"], saved["action"]["status"]), (1, 1, "aberto"))
        action = CommitteeAction.objects.get(number=1)
        self.assertEqual((action.subject, action.origin, action.indicator, action.responsible, action.created_by), ("Peso · Mai/2026", "indicador", "peso", "Ana", self.admin))
        self.assertEqual(CommitteeNote.objects.get(indicator="peso", dimension="").action_number, 1)
        # Salvar de novo atualiza a mesma ação (sem número para digitar e sem duplicar).
        done = {**plan, "status": "concluido", "resultado": "Carteira revisada", "assunto": action.subject, "data_comite": action.committee_date.isoformat(), "origem": action.origin}
        again = self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": "Parada da extrusora 3 (9 dias)", "plano": done}).json()
        self.assertEqual((again["action"]["number"], again["action"]["status"]), (1, "concluido"))
        self.assertEqual(CommitteeAction.objects.count(), 1)
        self.assertIsNotNone(CommitteeAction.objects.get(number=1).completed_at)
        # Sem o plano, a justificativa continua ligada à ação.
        self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "peso", "texto": "Parada da extrusora 3 e falta de resina"})
        self.assertEqual(CommitteeNote.objects.get(indicator="peso", dimension="").action_number, 1)
        refused = self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "faturamento", "texto": "x", "plano": {**plan, "responsavel": ""}})
        self.assertEqual(refused.status_code, 400)
        self.assertIn("Informe o responsável.", refused.json()["error"])
        self.assertEqual(self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, "indicador": "faturamento", "texto": "x", "plano": "1"}).status_code, 400)
        page = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertNotContains(page, 'id="cmNoteAction"')  # o nº da ação não é mais digitado
        self.assertContains(page, 'id="cmNotePlan"')
        self.assertEqual([item["value"] for item in page.context["page_config"]["kinds"]], ["plano", "decisao"])
        linked = next(item for item in page.context["panel_payload"]["actions"] if item["number"] == 1)
        self.assertEqual((linked["board_key"], linked["result"]), ("comercial", "Carteira revisada"))

    def test_justification_and_action_per_grouping(self):
        plan = {"tipo": "plano", "descricao": "Visitar os 3 maiores clientes", "responsavel": "Rui", "diretoria": "comercial", "prazo": "2026-06-20", "status": "aberto"}
        payload = {"ano": 2026, "mes": 5, "indicador": "faturamento", "dimensao": "r", "item": "10048", "item_label": "Representante Um"}
        # No agrupamento a justificativa é opcional: só a ação já basta.
        saved = self.post("dashesCommitteeNoteSave", {**payload, "texto": "", "plano": plan}).json()
        self.assertEqual(saved["note"]["dimension"], "r")
        self.assertEqual(CommitteeAction.objects.get(number=saved["action"]["number"]).subject, "Faturamento · Representante Um · Mai/2026")
        self.post("dashesCommitteeNoteSave", {**payload, "texto": "Férias do representante"})
        note = CommitteeNote.objects.get(indicator="faturamento", dimension="r", item="10048")
        self.assertEqual((note.text, note.item_label, note.action_number), ("Férias do representante", "Representante Um", saved["action"]["number"]))
        self.assertFalse(CommitteeNote.objects.filter(indicator="faturamento", dimension="").exists())  # o indicador continua sem justificativa
        for wrong in ({**payload, "dimensao": "x"}, {**payload, "item": ""}, {**payload, "indicador": "ata"}):
            self.assertEqual(self.post("dashesCommitteeNoteSave", {**wrong, "texto": "y"}).status_code, 400)
        data = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5").context["panel_payload"]
        self.assertEqual([(item["indicator"], item["dimension"], item["item"], item["text"]) for item in data["group_notes"]],
                         [("faturamento", "r", "10048", "Férias do representante")])
        self.assertTrue(next(row for row in data["rows"] if row["key"] == "faturamento")["note_required"])  # o indicador ainda pede a sua
        composition = self.client.get(reverse("dashesCommitteeDetail") + "?composicao=1&ano=2026&mes=5").json()
        reps = next(dim for dim in composition["indicators"]["faturamento"]["dims"] if dim["key"] == "r")
        self.assertIn("10048", [row["key"] for row in reps["rows"]])
        minutes = self.client.get(reverse("dashesCommitteeMinutes") + "?ano=2026&mes=5&data=2026-06-10")
        self.assertContains(minutes, "Por agrupamento: o que explica o mês")
        self.assertContains(minutes, "Faturamento (R$) · Representante: Representante Um")
        self.assertContains(minutes, "Visitar os 3 maiores clientes")

    # ---- Fechar o mês
    def close(self, year=2026, month=5, **extra):
        return self.post("dashesCommitteeMonthClose", {"ano": year, "mes": month, "confirmado": True, **extra})

    def justify_and_close(self, year=2026, month=5):
        refused = self.close(year, month)
        self.assertEqual(refused.status_code, 400)
        for item in refused.json()["missing"]:
            CommitteeNote.objects.create(year=year, month=month, indicator=item["key"], text=f"Fato e número de {item['tab']}")
        response = self.close(year, month)
        self.assertEqual(response.status_code, 200, response.content)
        return response

    def test_close_month_needs_permission_confirmation_and_the_notes(self):
        user = User.objects.create_user(username="super6", password="x", userId="super6", email="s6@example.com")
        DashboardAccess.objects.create(user=user, dashboard=Dashboard.objects.get(slug="commercial-committee"))
        self.login(user)
        refused = self.close()
        self.assertEqual(refused.status_code, 403)
        self.assertIn("fechar o mês", refused.json()["error"])
        self.assertNotContains(self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5"), 'id="cmCloseMonth"')
        self.login(self.admin)
        self.assertEqual(self.post("dashesCommitteeMonthClose", {"ano": 2026, "mes": 5}).status_code, 400)  # sem a confirmação
        today = datetime.date.today()
        running = self.close(today.year, today.month)
        self.assertEqual(running.status_code, 400)
        self.assertIn("ainda não terminou", running.json()["error"])
        # Maio: faturamento, peso e preço "Abaixo" sem justificativa: não fecha.
        missing = self.close()
        self.assertEqual(missing.status_code, 400)
        self.assertEqual([item["key"] for item in missing.json()["missing"]], ["faturamento", "peso", "preco"])
        self.assertIn("Falta a justificativa obrigatória em Faturamento, Peso, Preço médio", missing.json()["error"])
        panel = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertContains(panel, 'id="cmCloseMonth"')
        close = panel.context["page_config"]["close"]
        self.assertEqual((close["can_close"], close["allowed"], close["closed"], len(close["missing"])), (False, True, None, 3))
        self.assertFalse(CommitteeMonthClose.objects.exists())
        response = self.justify_and_close()
        closed = response.json()["closed"]
        self.assertEqual((closed["label"], closed["by"], closed["data_at"]), ("maio de 2026", "comite", "10:00:00"))
        item = CommitteeMonthClose.objects.get()
        self.assertEqual((item.year, item.month, item.closed_by), (2026, 5, self.admin))
        self.assertEqual(sorted(item.snapshot["rows"]), sorted(committee.INDICATOR_KEYS))
        self.assertEqual((item.snapshot["rows"]["faturamento"]["real"], item.snapshot["rows"]["faturamento"]["status"]), (860.0, "abaixo"))
        # A foto de cada filial vai junto (as notas simuladas são todas da Matriz).
        self.assertEqual(sorted(item.snapshot["units"]), sorted(str(code) for code, _name in committee.BRANCHES))
        self.assertEqual(item.snapshot["units"]["1"]["rows"]["faturamento"]["real"], 860.0)
        self.assertEqual(item.snapshot["units"]["4"]["rows"]["faturamento"]["real"], 0.0)
        again = self.close()
        self.assertEqual(again.status_code, 409)
        self.assertIn("está fechado desde", again.json()["error"])
        self.assertEqual(CommitteeMonthClose.objects.count(), 1)

    def test_closed_month_does_not_change_anymore(self):
        CommitteeAction.objects.create(number=1, committee_date=TODAY, subject="Peso", description="Revisar", responsible="Ana", deadline=TODAY)
        self.justify_and_close()
        # Justificativas (do indicador, do agrupamento e da ata) e a ação pelo painel: recusadas.
        for payload in ({"indicador": "peso", "texto": "Outra"}, {"indicador": "novos", "texto": "Nova"},
                        {"indicador": "faturamento", "dimensao": "r", "item": "10048", "item_label": "Representante Um", "texto": "x"},
                        {"indicador": "ata", "texto": "Participantes"},
                        {"indicador": "peso", "texto": "Outra", "plano": {"descricao": "Rever", "responsavel": "Ana", "prazo": "2026-12-30"}}):
            response = self.post("dashesCommitteeNoteSave", {"ano": 2026, "mes": 5, **payload})
            self.assertEqual(response.status_code, 409, payload)
            self.assertIn("não aceita mais alterações", response.json()["error"])
        self.assertEqual(CommitteeNote.objects.filter(indicator="peso").get().text, "Fato e número de Peso")
        self.assertEqual(CommitteeAction.objects.count(), 1)
        # As ações seguem o próprio ciclo em Ações e decisões.
        self.assertEqual(self.action(numero=1, status="andamento").status_code, 200)
        # Metas e números digitados: maio não muda; os outros meses, sim; reenviar o mesmo valor de maio é ignorado.
        refused = self.post("dashesCommitteeGoalsSave", {"ano": 2026, "metas": {"novos": {"5": "3", "6": "4"}}})
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Maio de 2026 está fechado", refused.json()["error"])
        self.assertFalse(CommitteeValue.objects.exists())
        saved = self.post("dashesCommitteeGoalsSave", {"ano": 2026, "metas": {"novos": {"5": "", "6": "4"}}, "notas": {"novos": "pré-comitê"}})
        self.assertEqual((saved.status_code, saved.json()["changed"]), (200, 1))
        self.assertEqual(list(CommitteeValue.objects.values_list("month", flat=True)), [6])
        # O ERP, o orçamento e a tolerância mudam depois: maio fica como foi fechado; junho segue o ERP.
        late = committee.build_facts(LINES + [line(5, 10, 300, 100, 5000, 4000), line(6, 11, 300, 10, 100, 80)], CUSTOMERS)
        late.update(start_mk=committee.month_key(2024, 1) - committee.LOOKBACK, loaded_at="11:00:00")
        self.patches["load_facts"].side_effect = lambda year, today, unit=None: late if unit is None else committee.unit_facts(late, unit)
        self.patches["erp_goals"].side_effect = lambda year=2026, unit=None: {**fake_goals(), "faturamento": [3000.0] * 12}
        CommitteeValue.objects.create(year=0, month=0, key=committee.TOLERANCE_KEY, value=Decimal("0.9"))
        data = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5&formato=json").json()
        revenue = next(row for row in data["rows"] if row["key"] == "faturamento")
        self.assertEqual((revenue["real"], revenue["goal"], revenue["status"]), (860.0, 2000.0, "abaixo"))
        self.assertEqual((revenue["series"]["real"][4], revenue["series"]["goal"][4]), (860.0, 2000.0))
        self.assertEqual((revenue["series"]["real"][5], revenue["series"]["goal"][5]), (100.0, 3000.0))
        self.assertEqual(data["closed"]["label"], "maio de 2026")
        self.assertEqual(data["closed_months"], [5])
        june = next(row for row in self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=6&formato=json").json()["rows"] if row["key"] == "faturamento")
        self.assertEqual(june["acc_real"], 1000 + 500 + 300 + 900 + 660 + 860 + 100)  # o acumulado usa maio como foi fechado
        # Telas: aviso, cadeado no mês, sem o botão e a ata só leitura.
        panel = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        self.assertContains(panel, "Maio de 2026 está fechado")
        self.assertContains(panel, "Mês fechado")
        self.assertNotContains(panel, 'id="cmCloseMonth"')
        self.assertTrue(next(chip for chip in panel.context["month_chips"] if chip["number"] == 5)["closed"])
        closing = panel.context["ritual"]["moments"][1]["blocks"][-1]["status"]
        self.assertEqual(closing["tone"], "good")
        self.assertTrue(closing["text"].startswith("mês fechado em "))
        minutes = self.client.get(reverse("dashesCommitteeMinutes") + "?ano=2026&mes=5&data=2026-06-10")
        self.assertContains(minutes, "Mês fechado em")
        self.assertNotContains(minutes, 'id="cmMinutesForm"')
        self.assertNotContains(minutes, 'id="cmCloseMonth"')
        goals = self.client.get(reverse("dashesCommitteeGoals") + "?ano=2026")
        self.assertEqual([item["month"] for item in goals.context["page_config"]["closed"]], [5])
        open_month = self.client.get(reverse("dashesCommitteeMinutes") + "?ano=2026&mes=4&data=2026-06-10")
        self.assertContains(open_month, 'id="cmMinutesForm"')

    def test_roteiro_closes_with_the_minutes(self):
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        closing = response.context["ritual"]["moments"][1]["blocks"][-1]
        self.assertEqual(closing["title"], "Fechamento")
        self.assertEqual(closing["href"], reverse("dashesCommitteeMinutes") + "?ano=2026&mes=5")
        self.assertEqual(response.context["nav"][-1]["label"], "Ata do comitê")

    def test_panel_has_the_fill_button_data(self):
        response = self.client.get(reverse("dashesCommitteePanel") + "?ano=2026&mes=5")
        config = response.context["page_config"]
        self.assertEqual(config["save_url"], reverse("dashesCommitteeGoalsSave"))
        manual = response.context["panel_payload"]["manual"]
        self.assertEqual(set(manual["goals"]), set(committee.MANUAL_GOALS))
        self.assertEqual(manual["goals"]["peso"]["locked"], [True] * 12)
        self.assertEqual(manual["weekly"]["oportunidades"]["label"], "Oportunidades abertas · valor ponderado (R$)")
        checks = {check["title"]: check for check in response.context["ritual"]["checks"]}
        self.assertEqual(checks["Oportunidades e pedidos em risco"]["href"], "#aba=painel")

    def test_goals_page_and_save(self):
        response = self.client.get(reverse("dashesCommitteeGoals") + "?ano=2026")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "O que falta ou precisa de validação")
        self.assertContains(response, "Oportunidades abertas (valor ponderado)")
        config = response.context["page_config"]
        self.assertEqual([row["key"] for row in config["rows"]], list(committee.MANUAL_GOALS))
        self.assertEqual(config["rows"][0]["locked"], [True] * 12)  # faturamento: o orçamento tem todos os meses
        self.assertEqual(config["rows"][2]["locked"], [False] * 12)
        self.assertEqual([row["key"] for row in config["weekly"]], ["oportunidades", "pedidos_risco"])
        payload = {"ano": 2026, "metas": {"positivacao": ["180", "1.200", ""] + [""] * 9}, "oportunidades": ["2.500.000,50"] + [""] * 11, "tolerancia": "7,5"}
        result = self.post("dashesCommitteeGoalsSave", payload).json()
        self.assertEqual(result["changed"], 4)
        self.assertEqual(float(CommitteeValue.objects.get(year=2026, month=2, key="meta.positivacao").value), 1200.0)
        self.assertEqual(float(CommitteeValue.objects.get(year=2026, month=1, key=committee.OPPORTUNITIES_KEY).value), 2500000.5)
        self.assertEqual(committee.tolerance(), 0.075)
        payload["metas"]["positivacao"][1] = ""
        self.post("dashesCommitteeGoalsSave", payload)
        self.assertFalse(CommitteeValue.objects.filter(year=2026, month=2, key="meta.positivacao").exists())
        self.assertEqual(self.post("dashesCommitteeGoalsSave", {"ano": 2026, "metas": {"novos": ["abc"]}}).status_code, 400)
        self.assertEqual(self.post("dashesCommitteeGoalsSave", {"ano": 2026, "metas": {"novos": ["-3"]}}).status_code, 400)
        self.assertEqual(self.post("dashesCommitteeGoalsSave", {"ano": 2026, "tolerancia": "150"}).status_code, 400)
        self.assertEqual(self.post("dashesCommitteeGoalsSave", {"ano": "x"}).status_code, 400)


# O pedido das notas (valor e peso originais, já rateados pela consulta): maio tem um pedido faturado acima do
# pedido (420 contra 400) e um com saldo cancelado (440 contra 500); a nota de janeiro bate com o pedido; as aparas
# (fora do recorte) não contam.
ORDER_LINES = [
    line(1, 1, 100, 100, 1000, 800, pedido_bruto=1000, pedido_sem_impostos=800, pedido_peso=100),
    line(1, 2, 101, 50, 500, 400),
    line(1, 3, 300, 20, 300, 240, representante=10071),
    line(2, 4, 100, 80, 900, 720),
    line(3, 5, 200, 60, 660, 528),
    line(5, 6, 300, 30, 420, 336, representante=10071, pedido_bruto=400, pedido_sem_impostos=320, pedido_peso=28),
    line(5, 7, 200, 40, 440, 352, pedido_bruto=500, pedido_sem_impostos=400, pedido_peso=50),
    line(5, 8, 200, 500, 100, 90, familia="APARAS LISAS FLEXIVEIS", pedido_bruto=999, pedido_sem_impostos=999, pedido_peso=999),
]


def order_facts(lines=ORDER_LINES):
    facts = committee.build_facts(lines, CUSTOMERS)
    facts["start_mk"] = committee.month_key(2024, 1) - committee.LOOKBACK
    facts["loaded_at"] = "10:00:00"
    return facts


class CommitteeOrderValueTests(NamesMixin, TestCase):
    """O valor e o peso do pedido ao lado do faturamento e do peso: no mês da nota, no mesmo recorte, com o filtro de
    filial, nas tabelas, no "Expandir dados", na composição, no top 100 e na foto do fechamento."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.facts = order_facts()
        patcher = mock.patch.object(committee, "load_facts", side_effect=lambda year, today, unit=None: self.facts if unit is None else committee.unit_facts(self.facts, unit))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(committee, "erp_goals", side_effect=fake_goals)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_order_follows_the_invoice_month_and_the_scope(self):
        may = committee.month_metrics(self.facts, committee.month_key(2026, 5))
        self.assertEqual((may["n"], may["pn"], may["pt"], may["k"], may["pk"]), (860.0, 900.0, 720.0, 70.0, 78.0))
        self.assertEqual(committee.indicator_values(may, sales_budget.BASIS_GROSS)["pedido_valor"], 900.0)
        self.assertEqual(committee.indicator_values(may, sales_budget.BASIS_NET)["pedido_valor"], 720.0)
        self.assertEqual(committee.indicator_values(may, sales_budget.BASIS_GROSS)["pedido_peso"], 78.0)
        # Na filial, só as notas dela (todas da unidade 1 aqui) e nada nas outras.
        self.assertEqual(committee.month_metrics(committee.unit_facts(self.facts, 1), committee.month_key(2026, 5))["pn"], 900.0)
        self.assertEqual(committee.month_metrics(committee.unit_facts(self.facts, 2), committee.month_key(2026, 5))["pn"], 0.0)

    def test_panel_rows_bring_the_order_next_to_revenue_and_weight(self):
        data = committee.panel_data(2026, 5, TODAY)
        rows = {row["key"]: row for row in data["rows"]}
        revenue, weight = rows["faturamento"]["order"], rows["peso"]["order"]
        self.assertEqual((revenue["real"], revenue["acc_real"], revenue["previous"]), (900.0, 1900.0, 0.0))  # maio/2025 sem nota
        self.assertEqual((weight["real"], weight["acc_real"]), (78.0, 178.0))
        self.assertEqual(revenue["series"]["real"][:6], [1000.0, 0.0, 0.0, 0.0, 900.0, 0.0])
        self.assertEqual(len(revenue["series"]["previous2"]), 12)
        self.assertTrue(all(rows[key]["order"] is None for key in committee.INDICATOR_KEYS if key not in ("faturamento", "peso")))
        json.dumps(data)

    def test_closed_month_keeps_the_order_of_the_snapshot(self):
        data = committee.panel_data(2026, 5, TODAY)
        snapshot = committee.close_snapshot(data)
        self.assertEqual(snapshot["rows"]["faturamento"]["order"], {"real": 900.0, "previous": 0.0, "acc_real": 1900.0, "acc_previous": 0.0})
        self.assertNotIn("order", snapshot["rows"]["positivacao"])
        CommitteeMonthClose.objects.create(year=2026, month=5, snapshot=snapshot)
        # Depois do fechamento o ERP muda (o saldo do pedido 7 é reaberto e o rateio cai): o mês fechado não muda.
        changed = [dict(row) for row in ORDER_LINES]
        changed[6].update(pedido_bruto=440, pedido_sem_impostos=352, pedido_peso=40)
        self.facts = order_facts(changed)
        rows = {row["key"]: row for row in committee.panel_data(2026, 5, TODAY)["rows"]}
        self.assertEqual((rows["faturamento"]["order"]["real"], rows["peso"]["order"]["real"]), (900.0, 78.0))
        self.assertEqual(rows["faturamento"]["order"]["series"]["real"][4], 900.0)

    def test_old_snapshot_without_the_order_uses_the_erp(self):
        data = committee.panel_data(2026, 5, TODAY)
        snapshot = committee.close_snapshot(data)
        for row in snapshot["rows"].values():
            row.pop("order", None)
        CommitteeMonthClose.objects.create(year=2026, month=5, snapshot=snapshot)
        rows = {row["key"]: row for row in committee.panel_data(2026, 5, TODAY)["rows"]}
        self.assertEqual((rows["faturamento"]["real"], rows["faturamento"]["order"]["real"]), (860.0, 900.0))

    def test_drill_composition_and_top_bring_the_order(self):
        result = committee.drill(self.facts, "faturamento", 2026, [5], sales_budget.BASIS_GROSS, lambda code: f"/c/{code}/")
        summary = {item["label"]: item["value"] for item in result["summary"]}
        self.assertEqual((summary["Faturamento"], summary["Valor do pedido"], summary["Peso do pedido"]), ("R$ 860,00", "R$ 900,00", "78 kg"))
        sections = {section["key"]: section for section in result["sections"]}
        self.assertEqual([(row["value"], row["order_value"], row["order_kg"]) for row in sections["u"]["rows"]], [(860.0, 900.0, 78.0)])
        self.assertIn("order_value", [column["key"] for column in sections["clientes"]["columns"]])
        customers = {row["customer"]: row for row in sections["clientes"]["rows"]}
        self.assertEqual((customers["BETA LTDA"]["order_value"], customers["JOAO PRODUTOR"]["order_kg"]), (500.0, 28.0))
        orders = {row["order"]: row for row in committee.drill(self.facts, "pedidos", 2026, [5], sales_budget.BASIS_GROSS)["sections"][0]["rows"]}
        self.assertEqual((orders["7"]["value"], orders["7"]["order_value"]), (440.0, 500.0))
        net = committee.drill(self.facts, "peso", 2026, [5], sales_budget.BASIS_NET)
        self.assertEqual({item["label"]: item["value"] for item in net["summary"]}["Valor do pedido"], "R$ 720,00")
        buyers = committee.drill(self.facts, "positivacao", 2026, [5], sales_budget.BASIS_GROSS)
        self.assertEqual(sorted(row["order_value"] for row in buyers["sections"][0]["rows"]), [400.0, 500.0])
        composition = committee.composition(self.facts, 2026, 5, sales_budget.BASIS_GROSS)
        revenue = composition["indicators"]["faturamento"]
        self.assertEqual((revenue["total"]["order_now"], revenue["order"]), (900.0, True))
        self.assertEqual(revenue["dims"][0]["rows"][0]["order_now"], 900.0)
        self.assertEqual(composition["indicators"]["peso"]["total"]["order_now"], 78.0)
        self.assertFalse(composition["indicators"]["pedidos"]["order"])
        # Positivação por cliente: o pedido das notas de cada grupo no mês, ao lado do que faturou.
        buyers = next(dim for dim in composition["indicators"]["positivacao"]["dims"] if dim["key"] == "c")
        self.assertEqual(sorted((row["value_now"], row["order_value_now"]) for row in buyers["rows"] if row["value_now"]), [(420.0, 400.0), (440.0, 500.0)])
        self.assertNotIn("order_now", composition["indicators"]["pedidos"]["dims"][0]["rows"][0])
        top = committee.top_customers(self.facts, 2026, 5, sales_budget.BASIS_GROSS)
        alfa = next(row for row in top["rows"] if row["name"] == "COOP ALFA")
        self.assertEqual((alfa["value"], alfa["order_value"], alfa["order_kg"]), (2400.0, 1000.0, 100.0))
        self.assertEqual(top["order_total"], 1900.0)
        customer = committee.customer_drill(self.facts, "J22222222", 2026, 5, sales_budget.BASIS_GROSS)
        self.assertEqual(customer["sections"][0]["rows"][4]["order_value"], 500.0)

    def test_minutes_show_the_order_under_revenue_and_weight(self):
        data = committee.panel_data(2026, 5, TODAY)
        rows = {row["key"]: row for row in committee.minutes(data, TODAY, [])["rows"]}
        self.assertEqual((rows["faturamento"]["order"]["real"], rows["faturamento"]["order"]["vs"]), ("R$ 900", "-4,4%"))  # 860 ÷ 900 − 1
        self.assertEqual(rows["peso"]["order"]["label"], "Peso do pedido")
        self.assertIsNone(rows["positivacao"]["order"])

    def test_current_month_brings_the_order_of_the_invoices(self):
        payload = {"basis": sales_budget.BASIS_GROSS, "billing": [{"m": 5, "n": 860.0, "t": 688.0, "k": 70.0}], "orders": [],
                   "goals": {"units": []}, "business": [{"m": 5, "total": 20, "elapsed": 10}]}
        with mock.patch.object(budget_panel, "budget_payload", return_value=payload):
            current = committee.current_month_summary(datetime.date(2026, 5, 20))
        self.assertEqual((current["billed_value"], current["billed_order_value"], current["billed_order_kg"]), (860.0, 900.0, 78.0))

    def test_queries_carry_the_order_allocation(self):
        self.assertIn("PEDIDO_BRUTO", committee.LINES_SQL)
        self.assertIn("LEFT JOIN E075DER DER", committee.LINES_SQL)
        self.assertIn("NVL(PI.QTDFAT, 0) + NVL(PI.QTDABE, 0)", committee.LINES_SQL)
        sql = budget_panel.INVOICE_LINES_SQL.format(extra="")
        self.assertIn("COM_PEDIDO", sql)
        self.assertIn("PEDIDO_SEM_IMPOSTOS", sql)
