"""
Endpoint for the ForwardAuth middleware of Traefik that protects the authoring MFE, so that a browser that opens
it without a Studio session goes through the Studio login first.

The authoring MFE is served by the ``mfe`` service, not by Studio, and authenticates with the JWT cookie of the LMS.
Saving (``xblock_handler`` and a few other views), however, needs the Studio session. A user who is logged in to the
LMS but has no Studio session opens the MFE, sees it working, and the first save is redirected into the CMS-LMS
OAuth2 dance, which the browser blocks on its final, cross-origin step (CORS). The login that the dance completes
in the background also rotates the CSRF token, so the next saves fail too (fccn/nau-technical#1036, #1226).

``TouchSessionMiddleware`` keeps a live session alive, but nothing creates the first one. This view does that, for
page navigations only: with no session it answers Traefik with a redirect to the Studio login, which comes back to
the same page, and Traefik hands it to the browser.
"""
import logging
import re
from typing import Optional
from urllib.parse import quote

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

log = logging.getLogger(__name__)

# Set when the browser is sent to the login. If it comes back with no session, so the login did not work (for
# instance because the browser drops cookies), the page is let through instead of redirecting it in a loop.
GATE_COOKIE_NAME = "nau_studio_gate"
GATE_COOKIE_MAX_AGE_SECONDS = 20

# The only URLs a browser is sent back to, whatever the forwarded headers say
AUTHORING_URI_PATTERN = re.compile(r"/authoring(?:[/?#][^\s\\]*)?")


def _is_page_navigation(request: HttpRequest) -> bool:
    """
    Tell whether the forwarded request is the browser opening a page, as opposed to loading a script or calling an API.
    """
    if request.headers.get("X-Forwarded-Method", "GET") != "GET":
        return False
    fetch_mode = request.headers.get("Sec-Fetch-Mode")
    if fetch_mode is not None:
        return fetch_mode == "navigate"
    return "text/html" in request.headers.get("Accept", "")


def _login_redirect(request: HttpRequest) -> Optional[HttpResponse]:
    """
    Return the redirect to the Studio login that brings the browser back to the page it asked for, or None when the
    page can be served as it is.
    """
    if not getattr(settings, "NAU_STUDIO_SESSION_GATE_ENABLED", True):
        return None
    if not _is_page_navigation(request) or request.user.is_authenticated:
        return None
    if GATE_COOKIE_NAME in request.COOKIES:
        return None

    forwarded_uri = request.headers.get("X-Forwarded-Uri", "")
    if not AUTHORING_URI_PATTERN.fullmatch(forwarded_uri):
        return None

    # Traefik makes a relative Location absolute using the address of this service, so the URL has to be absolute
    response = HttpResponseRedirect(f"{settings.CMS_ROOT_URL}{settings.LOGIN_URL}?next={quote(forwarded_uri, safe='')}")
    response.set_cookie(
        GATE_COOKIE_NAME,
        "1",
        max_age=GATE_COOKIE_MAX_AGE_SECONDS,
        secure=settings.CMS_ROOT_URL.startswith("https://"),
        httponly=True,
        samesite="Lax",
    )
    return response


@never_cache
@require_safe
def session_gate(request: HttpRequest) -> HttpResponse:
    """
    ForwardAuth target: 200 lets Traefik serve the request, anything else is returned to the browser instead.

    It fails open, so that a problem here never keeps anyone out of the authoring MFE.
    """
    try:
        redirect = _login_redirect(request)
    except Exception:  # pylint: disable=broad-except
        log.exception("Could not check the Studio session of a request to the authoring MFE")
        redirect = None

    return HttpResponse(status=200) if redirect is None else redirect
