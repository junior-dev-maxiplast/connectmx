"""Entrar com Google (OAuth 2.0 / OpenID Connect).

Só abre sessão para quem já está cadastrado: o e-mail devolvido pelo Google
tem de ser de um usuário ativo do ConnectMX. Não cria conta nenhuma, então
o cadastro interno continua sendo quem decide quem entra.

Configuração (.env):
    GOOGLE_OAUTH_CLIENT_ID      ID do cliente OAuth (Google Cloud Console)
    GOOGLE_OAUTH_CLIENT_SECRET  segredo do cliente
    GOOGLE_OAUTH_ALLOWED_DOMAIN domínio aceito (padrão: maxiplast.com.br)

No Console, a URI de redirecionamento autorizada é
    <endereço público>/main/login/google/retorno/
"""

import logging
import secrets
from urllib.parse import urlencode

import jwt
import requests
from django.conf import settings
from django.contrib.auth import REDIRECT_FIELD_NAME, get_user_model, login
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
SESSION_KEY = "google_oauth"

# De onde o usuário veio: o retorno volta para a mesma tela de login em caso de erro.
ORIGINS = {"portal": "portalLoginPage", "main": "loginPage"}

ERROR_MESSAGES = {
    "unavailable": "O acesso com Google não está configurado. Fale com a equipe de TI.",
    "cancelled": "O acesso com Google foi cancelado.",
    "invalid": "Não foi possível confirmar o acesso com Google. Tente novamente.",
    "domain": "Use sua conta Google @{domain}.",
    "not_found": "Seu e-mail não está cadastrado no portal. Fale com a equipe de TI.",
    "inactive": "Seu usuário está desativado. Fale com a equipe de TI.",
}


def google_login_enabled():
    return bool(settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET)


def google_error_message(code):
    """Mensagem amigável para o ?google_error= da tela de login."""
    message = ERROR_MESSAGES.get(code or "")
    if message:
        return message.format(domain=settings.GOOGLE_OAUTH_ALLOWED_DOMAIN)
    return None


def _callback_url(request):
    path = reverse("googleLoginCallback")
    base = getattr(settings, "CONNECTMX_PUBLIC_URL", "")
    return f"{base}{path}" if base else request.build_absolute_uri(path)


def _back_to_login(origin, code, next_url=""):
    params = {"google_error": code}
    if next_url:
        params[REDIRECT_FIELD_NAME] = next_url
    return redirect(f"{reverse(ORIGINS.get(origin, 'loginPage'))}?{urlencode(params)}")


def _landing(user):
    return "index" if getattr(user, "is_support_staff", False) else "portalDemandPage"


def google_login_start(request):
    origin = request.GET.get("origem") if request.GET.get("origem") in ORIGINS else "main"
    next_url = request.GET.get(REDIRECT_FIELD_NAME) or ""

    if not google_login_enabled():
        return _back_to_login(origin, "unavailable", next_url)

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    request.session[SESSION_KEY] = {
        "state": state,
        "nonce": nonce,
        "origin": origin,
        "next": next_url,
    }

    params = {
        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
        "redirect_uri": _callback_url(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "prompt": "select_account",
        # Só sugestão para a tela do Google: a checagem real é feita no retorno.
        "hd": settings.GOOGLE_OAUTH_ALLOWED_DOMAIN,
    }
    return redirect(f"{AUTHORIZE_URL}?{urlencode(params)}")


def _exchange_code(request, code):
    """Troca o code pelo id_token e devolve as claims, ou None."""
    try:
        response = requests.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
                "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
                "redirect_uri": _callback_url(request),
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
    except requests.RequestException:
        logger.exception("Falha ao falar com o Google na troca do code")
        return None
    if response.status_code != 200:
        logger.warning("Google recusou a troca do code: %s %s", response.status_code, response.text[:300])
        return None

    id_token = (response.json() or {}).get("id_token")
    if not id_token:
        return None
    # O id_token veio direto do endpoint de token do Google, por TLS e autenticado
    # com o segredo do cliente, então a assinatura não precisa ser conferida de
    # novo (OpenID Connect Core 3.1.3.7). Audiência, emissor e validade sim.
    try:
        return jwt.decode(
            id_token,
            options={"verify_signature": False, "verify_exp": True, "verify_aud": True},
            audience=settings.GOOGLE_OAUTH_CLIENT_ID,
            algorithms=["RS256"],
        )
    except jwt.PyJWTError:
        logger.warning("id_token do Google inválido", exc_info=True)
        return None


def google_login_callback(request):
    pending = request.session.pop(SESSION_KEY, None) or {}
    origin = pending.get("origin", "main")
    next_url = pending.get("next", "")

    if request.GET.get("error"):
        return _back_to_login(origin, "cancelled", next_url)

    state = request.GET.get("state") or ""
    code = request.GET.get("code") or ""
    if not pending or not code or not secrets.compare_digest(state, pending.get("state", "")):
        return _back_to_login(origin, "invalid", next_url)

    claims = _exchange_code(request, code)
    if (
        not claims
        or claims.get("iss") not in GOOGLE_ISSUERS
        or claims.get("nonce") != pending.get("nonce")
        or not claims.get("email_verified")
    ):
        return _back_to_login(origin, "invalid", next_url)

    email = (claims.get("email") or "").strip().lower()
    domain = settings.GOOGLE_OAUTH_ALLOWED_DOMAIN.lower()
    if (claims.get("hd") or "").lower() != domain or not email.endswith(f"@{domain}"):
        return _back_to_login(origin, "domain", next_url)

    user = get_user_model().objects.filter(email__iexact=email).first()
    if user is None:
        return _back_to_login(origin, "not_found", next_url)
    if not user.is_active:
        return _back_to_login(origin, "inactive", next_url)

    login(request, user, backend=settings.AUTHENTICATION_BACKENDS[0])

    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect(_landing(user))
