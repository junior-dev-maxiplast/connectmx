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
from .models import CommitteeAction, CommitteeNote, CommitteeValue, Dashboard, DashboardAccess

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


def fake_goals(year=2026):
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
        self.assertEqual(revenue["total"], {"now": 860.0, "before": 1000.0})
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
            patcher = mock.patch.object(committee, value, side_effect=(lambda year, today: fake_facts()) if value == "load_facts" else fake_goals)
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
        self.mocks["erp_goals"].side_effect = lambda year: {**fake_goals(), "faturamento": [950.0] * 12}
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
        half = lambda year: {**fake_goals(), "faturamento": [2000.0] * 6 + [None] * 6, "peso": [150.0] * 6 + [None] * 6}  # noqa: E731
        for name, side_effect in (("load_facts", lambda year, today: fake_facts()), ("erp_goals", half)):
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
            ("load_facts", {"side_effect": lambda year, today: fake_facts()}),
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
