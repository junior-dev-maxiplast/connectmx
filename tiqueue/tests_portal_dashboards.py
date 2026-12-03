"""Aba Dashboards do Helpdesk e confirmação de troca de área."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import PortalDemand
from .portal_dashboard_views import build_dashboard

User = get_user_model()


def make_user(username, **extra):
    return User.objects.create_user(
        username=username, password="x", userId=username[:18], email=f"{username}@example.com", **extra
    )


def make_demand(requester, **extra):
    return PortalDemand.objects.create(requester=requester, title="Impressora", **extra)


@override_settings(ALLOWED_HOSTS=["testserver"])
class PortalDashboardTests(TestCase):
    def setUp(self):
        self.ana = make_user("ana")
        self.bruno = make_user("bruno")
        self.agent = make_user("atendente", is_support_attendant=True)
        now = timezone.now()
        make_demand(self.ana)
        done = make_demand(self.ana, status=PortalDemand.STATUS_COMPLETED, assigned_to=self.agent)
        PortalDemand.objects.filter(pk=done.pk).update(
            created_at=now - timedelta(hours=10),
            completed_at=now - timedelta(hours=4),
            resolution_due_at=now,
            feedback_rating=9,
        )
        make_demand(self.bruno)

    def test_requester_sees_only_own_tickets(self):
        data = build_dashboard(self.ana, 90)
        self.assertFalse(data["is_staff_view"])
        self.assertEqual(data["kpis"]["opened"], 2)
        self.assertEqual(data["kpis"]["open_now"], 1)
        self.assertEqual(data["by_attendant"], [])

    def test_attendant_sees_everything_with_sla_and_rating(self):
        data = build_dashboard(self.agent, 90)
        k = data["kpis"]
        self.assertTrue(data["is_staff_view"])
        self.assertEqual(k["opened"], 3)
        self.assertEqual(k["closed"], 1)
        self.assertEqual(k["resolution_avg_h"], 6.0)
        self.assertEqual(k["sla_pct"], 100)
        self.assertEqual(k["rating_avg"], 9.0)
        self.assertEqual(sum(data["timeline"]["opened"]), 3)
        self.assertEqual(data["by_attendant"][0]["value"], 1)

    def test_page_renders_with_tab_and_period(self):
        self.client.force_login(self.agent)
        response = self.client.get(reverse("portalDashboardsPage"), {"periodo": "365"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["period_key"], "365")
        self.assertContains(response, "Concluídos por atendente")
        self.assertContains(response, 'class="mx-tab is-active" aria-current="page"')

    def test_other_helpdesk_pages_show_the_dashboards_tab(self):
        self.client.force_login(self.ana)
        response = self.client.get(reverse("portalMyDemandsPage"))
        self.assertContains(response, reverse("portalDashboardsPage"))
        self.assertNotContains(response, "Concluídos por atendente")

    def test_back_to_connectmx_asks_for_confirmation(self):
        self.client.force_login(self.agent)
        response = self.client.get(reverse("portalMyDemandsPage"))
        self.assertContains(response, 'data-app-switch="connectmx"')
        self.assertContains(response, "mxSwitchOverlay")

    def test_connectmx_sidebar_has_one_confirmed_helpdesk_link(self):
        self.client.force_login(self.agent)
        response = self.client.get(reverse("hubPage"))
        html = response.content.decode()
        self.assertEqual(html.count('data-app-switch="helpdesk"'), 1)
        self.assertNotIn(reverse("portalPendingDemandsPage"), html)
        self.assertNotIn(reverse("knowledgeConsultPage"), html)


@override_settings(ALLOWED_HOSTS=["testserver"])
class HelpdeskPanelInsideHelpdeskTests(TestCase):
    """O Painel do Helpdesk abre na aba Dashboards, com o menu do Helpdesk e sem o login do Dashes."""

    def setUp(self):
        from .models import Dashboard, DashboardAccess

        self.requester = make_user("solicita")
        self.agent = make_user("atende", is_support_attendant=True)
        DashboardAccess.objects.create(user=self.agent, dashboard=Dashboard.objects.get(slug="helpdesk"))
        self.demand = make_demand(self.requester)

    def test_attendant_with_access_gets_the_full_panel_in_the_helpdesk_shell(self):
        self.client.force_login(self.agent)
        response = self.client.get(reverse("portalDashboardsPage"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "tiqueue/portal_helpdesk_panel.html")
        html = response.content.decode()
        self.assertIn("Painel do Helpdesk", html)
        self.assertIn('id="mxPanelData"', html)
        self.assertIn("MaxiSys · Helpdesk", html)  # menu do Helpdesk, não o do Dashes
        self.assertNotIn(reverse("dashesLogoutPage"), html)
        self.assertEqual(response.context["payload"]["details_url"], reverse("portalDashboardsTickets"))

    def test_live_refresh_and_ticket_details_work_without_the_dashes_login(self):
        self.client.force_login(self.agent)
        data = self.client.get(reverse("portalDashboardsPage"), {"formato": "json"}).json()
        self.assertIn("rows", data)

        details = self.client.get(reverse("portalDashboardsTickets"), {"ids": str(self.demand.pk)})
        self.assertEqual(details.status_code, 200)
        self.assertIn("tickets", details.json())

    def test_requester_keeps_the_personal_summary_and_cannot_read_ticket_details(self):
        self.client.force_login(self.requester)
        response = self.client.get(reverse("portalDashboardsPage"))
        self.assertTemplateUsed(response, "tiqueue/portal_dashboards.html")
        self.assertNotContains(response, 'id="mxPanelData"')

        details = self.client.get(reverse("portalDashboardsTickets"), {"ids": str(self.demand.pk)})
        self.assertEqual(details.status_code, 403)

    def test_attendant_without_panel_access_keeps_the_summary(self):
        other = make_user("sem.painel", is_support_attendant=True)
        self.client.force_login(other)
        response = self.client.get(reverse("portalDashboardsPage"))
        self.assertTemplateUsed(response, "tiqueue/portal_dashboards.html")

    def test_the_dashes_panel_still_works_for_dashes_users(self):
        self.client.force_login(self.agent)
        session = self.client.session
        session["dashes_authenticated"] = True
        session.save()
        response = self.client.get(reverse("dashesHelpdeskPage"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "tiqueue/maxisys/panel_helpdesk.html")
        self.assertContains(response, 'id="mxPanelData"')
