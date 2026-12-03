"""Entrar com Google: só usuário cadastrado e ativo, só domínio da empresa."""

import time
from unittest import mock
from urllib.parse import parse_qs, urlparse

import jwt
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from generalapp import google_login

User = get_user_model()

GOOGLE = dict(
    ALLOWED_HOSTS=["testserver"],
    GOOGLE_OAUTH_CLIENT_ID="client-id.apps.googleusercontent.com",
    GOOGLE_OAUTH_CLIENT_SECRET="segredo",
    GOOGLE_OAUTH_ALLOWED_DOMAIN="maxiplast.com.br",
    CONNECTMX_PUBLIC_URL="",
)


def id_token(**overrides):
    claims = {
        "iss": "https://accounts.google.com",
        "aud": GOOGLE["GOOGLE_OAUTH_CLIENT_ID"],
        "exp": int(time.time()) + 300,
        "email": "fulano@maxiplast.com.br",
        "email_verified": True,
        "hd": "maxiplast.com.br",
        **overrides,
    }
    return jwt.encode(claims, "x" * 32, algorithm="HS256")


@override_settings(**GOOGLE)
class GoogleLoginTests(TestCase):
    def start(self, origem="portal", next_url=""):
        params = {"origem": origem}
        if next_url:
            params["next"] = next_url
        response = self.client.get(reverse("googleLoginStart"), params)
        query = parse_qs(urlparse(response["Location"]).query)
        return query["state"][0], query["nonce"][0]

    def callback(self, token_claims=None, **kwargs):
        state, nonce = self.start(**kwargs)
        claims = {"nonce": nonce, **(token_claims or {})}
        fake = mock.Mock(status_code=200)
        fake.json.return_value = {"id_token": id_token(**claims)}
        with mock.patch.object(google_login.requests, "post", return_value=fake):
            return self.client.get(reverse("googleLoginCallback"), {"state": state, "code": "abc"})

    def make_user(self, **extra):
        return User.objects.create_user(
            username="fulano", password="x", userId="fulano", email="Fulano@maxiplast.com.br", **extra
        )

    def test_start_redirects_to_google_with_domain_hint(self):
        response = self.client.get(reverse("googleLoginStart"), {"origem": "portal"})
        self.assertTrue(response["Location"].startswith(google_login.AUTHORIZE_URL))
        self.assertIn("hd=maxiplast.com.br", response["Location"])

    def test_registered_requester_signs_in_and_lands_on_portal(self):
        self.make_user()
        response = self.callback()
        self.assertRedirects(response, reverse("portalDemandPage"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), User.objects.get().pk)

    def test_attendant_lands_on_internal_panel(self):
        self.make_user(is_support_attendant=True)
        response = self.callback()
        self.assertRedirects(response, reverse("index"), fetch_redirect_response=False)

    def test_next_is_honoured(self):
        self.make_user()
        response = self.callback(next_url="/portal/chamados/")
        self.assertEqual(response["Location"], "/portal/chamados/")

    def test_unknown_email_is_refused(self):
        response = self.callback()
        self.assertIn("google_error=not_found", response["Location"])
        self.assertTrue(response["Location"].startswith(reverse("portalLoginPage")))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_user_is_refused(self):
        self.make_user(is_active=False)
        response = self.callback()
        self.assertIn("google_error=inactive", response["Location"])

    def test_other_domain_is_refused(self):
        User.objects.create_user(username="x", password="x", userId="x", email="x@gmail.com")
        response = self.callback({"email": "x@gmail.com", "hd": None})
        self.assertIn("google_error=domain", response["Location"])
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_state_is_refused(self):
        self.make_user()
        self.start()
        response = self.client.get(reverse("googleLoginCallback"), {"state": "forjado", "code": "abc"})
        self.assertIn("google_error=invalid", response["Location"])

    def test_wrong_nonce_is_refused(self):
        self.make_user()
        response = self.callback({"nonce": "outro"})
        self.assertIn("google_error=invalid", response["Location"])

    def test_wrong_audience_is_refused(self):
        self.make_user()
        response = self.callback({"aud": "outro-cliente"})
        self.assertIn("google_error=invalid", response["Location"])

    def test_portal_page_shows_google_button_and_hides_password_form(self):
        html = self.client.get(reverse("portalLoginPage")).content.decode()
        self.assertIn("Entrar com Google", html)
        self.assertIn('id="portalLoginForm" novalidate hidden', html)


@override_settings(ALLOWED_HOSTS=["testserver"], GOOGLE_OAUTH_CLIENT_ID="", GOOGLE_OAUTH_CLIENT_SECRET="")
class GoogleLoginDisabledTests(TestCase):
    def test_without_credentials_the_button_is_hidden(self):
        html = self.client.get(reverse("portalLoginPage")).content.decode()
        self.assertNotIn("Entrar com Google", html)
        self.assertNotIn(" hidden>", html)

    def test_start_returns_to_login_with_message(self):
        response = self.client.get(reverse("googleLoginStart"), {"origem": "portal"})
        self.assertIn("google_error=unavailable", response["Location"])
