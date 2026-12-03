"""Telas de parâmetros do Helpdesk em tabela, com filtros e gaveta de cadastro."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (
    PortalCannedResponse,
    PortalCompany,
    PortalDemandCustomField,
    PortalDemandCustomFieldOption,
    PortalDemandSlaPolicy,
    PortalRequesterAccount,
    PortalRequesterCollaborator,
    PortalRequesterSector,
    TaskGroup,
    TaskType,
)
from .views import _minutes_label

User = get_user_model()

PAGES = (
    "portalCompanyConfigPage",
    "portalRequesterAdminPage",
    "portalDemandFieldsConfigPage",
    "portalDemandSlaConfigPage",
    "portalDemandResponsesConfigPage",
)


@override_settings(ALLOWED_HOSTS=["testserver"])
class ParamsTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="param.admin", password="x", userId="param.admin", email="param.admin@example.com",
            is_system_admin=True,
        )
        self.client.force_login(self.admin)
        self.group = TaskGroup.objects.create(name="Infra")
        self.task_type = TaskType.objects.create(group=self.group, name="Rede")
        self.company = PortalCompany.objects.create(name="Maxiplast Matriz")
        self.sector = PortalRequesterSector.objects.create(name="Compras")


class LayoutTests(ParamsTestCase):
    def test_every_page_is_a_table_with_filters_and_a_drawer(self):
        for url_name in PAGES:
            with self.subTest(url_name=url_name):
                html = self.client.get(reverse(url_name)).content.decode()
                self.assertIn("data-hp-list=", html)
                self.assertIn("data-hp-search", html)
                self.assertIn('class="hp-drawer"', html)
                self.assertIn("helpdeskParams.js", html)
                # Sem o painel antigo de cartões e sem o radar operacional.
                self.assertNotIn("Radar operacional", html)
                self.assertNotIn("support-config-card", html)
                self.assertNotIn("mainQueue.css", html)

    def test_edit_link_opens_the_drawer_already_filled(self):
        url = reverse("portalCompanyConfigPage") + f"?edit_company={self.company.pk}"
        html = self.client.get(url).content.decode()
        self.assertIn('data-mode="edit"', html)
        self.assertIn("data-open hidden>", html)
        self.assertIn('value="Maxiplast Matriz"', html)

    def test_new_link_opens_an_empty_drawer(self):
        html = self.client.get(reverse("portalCompanyConfigPage") + "?novo=1").content.decode()
        self.assertIn('data-mode="create"', html)
        self.assertIn("data-open hidden>", html)

    def test_plain_visit_keeps_the_drawer_closed(self):
        html = self.client.get(reverse("portalCompanyConfigPage")).content.decode()
        self.assertNotIn("data-open hidden>", html)

    def test_saving_returns_to_the_list_with_the_record_highlighted(self):
        response = self.client.post(
            reverse("portalCompanyConfigPage"),
            {"form_type": "create_company", "portal_company-name": "Filial Sul", "portal_company-is_active": "on"},
        )
        company = PortalCompany.objects.get(name="Filial Sul")
        self.assertEqual(response.status_code, 302)
        self.assertIn("company_created=1", response.url)
        self.assertIn(f"foco={company.pk}", response.url)

    def test_invalid_form_keeps_the_drawer_open_with_errors(self):
        response = self.client.post(
            reverse("portalCompanyConfigPage"), {"form_type": "create_company", "portal_company-name": ""}
        )
        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn("data-open hidden>", html)
        self.assertIn("hd-field-error", html)

    def test_attendant_without_configuration_rights_sees_no_table(self):
        attendant = User.objects.create_user(
            username="so.atende", password="x", userId="so.atende", email="so.atende@example.com",
            is_support_attendant=True,
        )
        self.client.force_login(attendant)
        response = self.client.get(reverse("portalDemandSlaConfigPage"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["can_manage"])
        self.assertNotContains(response, "data-hp-list=")


class RequesterFlowTests(ParamsTestCase):
    def test_new_collaborator_goes_straight_to_creating_the_access(self):
        response = self.client.post(
            reverse("portalRequesterAdminPage"),
            {
                "form_type": "create_collaborator",
                "portal_collaborator-company": self.company.pk,
                "portal_collaborator-sector": self.sector.pk,
                "portal_collaborator-full_name": "Paula Souza",
                "portal_collaborator-registration_code": "7001",
                "portal_collaborator-email": "paula.souza@maxiplast.com.br",
                "portal_collaborator-is_active": "on",
            },
        )
        collaborator = PortalRequesterCollaborator.objects.get(registration_code="7001")
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"novo_acesso={collaborator.pk}", response.url)

        page = self.client.get(response.url)
        html = page.content.decode()
        self.assertEqual(page.context["new_access_for"], collaborator)
        self.assertEqual(page.context["account_form"].initial["username"], "paula.souza")
        self.assertIn('id="hpDrawerAccess"', html)
        self.assertIn("Defina agora o login dele no portal", html)

    def test_suggested_login_falls_back_to_registration_when_taken(self):
        User.objects.create_user(username="joao", password="x", userId="joao", email="outro@example.com")
        collaborator = PortalRequesterCollaborator.objects.create(
            company=self.company, sector=self.sector, full_name="João", registration_code="7002",
            email="joao@maxiplast.com.br",
        )
        page = self.client.get(reverse("portalRequesterAdminPage") + f"?novo_acesso={collaborator.pk}")
        self.assertEqual(page.context["account_form"].initial["username"], "7002")

    def test_sector_actions_come_back_to_the_sectors_tab(self):
        response = self.client.post(
            reverse("portalRequesterAdminPage"),
            {"form_type": "create_sector", "portal_sector-name": "Fiscal", "portal_sector-is_active": "on"},
        )
        sector = PortalRequesterSector.objects.get(name="Fiscal")
        self.assertIn("aba=setores", response.url)
        self.assertIn(f"foco=s{sector.pk}", response.url)
        page = self.client.get(response.url)
        self.assertEqual(page.context["active_view"], "setores")

    def test_row_shows_login_and_whether_access_is_released(self):
        collaborator = PortalRequesterCollaborator.objects.create(
            company=self.company, sector=self.sector, full_name="Rita Lima", registration_code="7003",
            email="rita@maxiplast.com.br",
        )
        user = User.objects.create_user(username="rita.lima", password="x", userId="7003", email="rita@maxiplast.com.br")
        PortalRequesterAccount.objects.create(collaborator=collaborator, user=user, is_active=True)
        html = self.client.get(reverse("portalRequesterAdminPage")).content.decode()
        self.assertIn("rita.lima", html)
        self.assertIn('data-f-acesso="liberado"', html)


class CustomFieldTests(ParamsTestCase):
    def _create_select_field(self):
        field = PortalDemandCustomField.objects.create(label="Unidade", field_type=PortalDemandCustomField.FIELD_SELECT)
        PortalDemandCustomFieldOption.objects.create(field=field, value="matriz", label="Matriz", sort_order=1)
        return field

    def test_field_can_be_edited_but_its_type_stays(self):
        field = PortalDemandCustomField.objects.create(label="Ramal", field_type=PortalDemandCustomField.FIELD_TEXT)
        response = self.client.post(
            reverse("portalDemandFieldsConfigPage") + f"?edit={field.pk}",
            {
                "form_type": "update_custom_field",
                "field_id": field.pk,
                "portal_field_edit-label": "Ramal de contato",
                "portal_field_edit-field_type": PortalDemandCustomField.FIELD_NUMBER,
                "portal_field_edit-is_required": "on",
                "portal_field_edit-task_groups": [self.group.pk],
            },
        )
        field.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(field.label, "Ramal de contato")
        self.assertEqual(field.field_type, PortalDemandCustomField.FIELD_TEXT)
        self.assertTrue(field.is_required)
        self.assertEqual(list(field.task_groups.all()), [self.group])

    def test_field_can_be_deactivated_and_stays_listed(self):
        field = PortalDemandCustomField.objects.create(label="Ramal", field_type=PortalDemandCustomField.FIELD_TEXT)
        self.client.post(reverse("portalDemandFieldsConfigPage"), {"form_type": "toggle_custom_field", "field_id": field.pk})
        field.refresh_from_db()
        self.assertFalse(field.is_active)
        html = self.client.get(reverse("portalDemandFieldsConfigPage")).content.decode()
        self.assertIn("Ramal", html)
        self.assertIn('data-status="inativo"', html)

    def test_duplicated_name_is_a_form_error_not_a_crash(self):
        PortalDemandCustomField.objects.create(label="Ramal", field_type=PortalDemandCustomField.FIELD_TEXT)
        response = self.client.post(
            reverse("portalDemandFieldsConfigPage"),
            {"form_type": "create_custom_field", "portal_field-label": "ramal", "portal_field-field_type": "text"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Já existe um campo com este nome.")

    def test_options_are_managed_inside_the_field_drawer(self):
        field = self._create_select_field()
        response = self.client.post(
            reverse("portalDemandFieldsConfigPage") + f"?edit={field.pk}",
            {"form_type": "create_custom_option", "field_id": field.pk, f"portal_option_{field.pk}-label": "Filial"},
        )
        self.assertIn(f"edit={field.pk}", response.url)
        self.assertTrue(field.options.filter(label="Filial").exists())

        option = field.options.get(label="Matriz")
        self.client.post(reverse("portalDemandFieldsConfigPage"), {"form_type": "toggle_custom_option", "option_id": option.pk})
        option.refresh_from_db()
        self.assertFalse(option.is_active)

        html = self.client.get(reverse("portalDemandFieldsConfigPage") + f"?edit={field.pk}").content.decode()
        self.assertIn('id="hpDrawerFieldEdit"', html)
        self.assertIn('form="hpOptionAdd"', html)


class SlaAndResponsesTests(ParamsTestCase):
    def test_deadlines_read_as_hours_and_days(self):
        self.assertEqual(_minutes_label(45), "45 min")
        self.assertEqual(_minutes_label(90), "1 h 30 min")
        self.assertEqual(_minutes_label(1440 + 120), "1 d 2 h")
        self.assertEqual(_minutes_label(0), "-")

    def test_sla_table_shows_readable_deadlines(self):
        PortalDemandSlaPolicy.objects.create(name="Padrão", first_response_minutes=90, resolution_minutes=2880)
        html = self.client.get(reverse("portalDemandSlaConfigPage")).content.decode()
        self.assertIn("1 h 30 min", html)
        self.assertIn("2 d", html)

    def test_toggling_a_response_highlights_it_on_return(self):
        canned = PortalCannedResponse.objects.create(title="Evidências", message="Envie um print do erro.")
        response = self.client.post(
            reverse("portalDemandResponsesConfigPage"), {"form_type": "toggle_canned", "canned_id": canned.pk}
        )
        self.assertIn("canned_toggled=1", response.url)
        self.assertIn(f"foco={canned.pk}", response.url)
