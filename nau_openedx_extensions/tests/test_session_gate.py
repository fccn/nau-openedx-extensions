"""
Tests for the Studio session gate, the ForwardAuth target of the authoring MFE.
"""
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase
from django.test.utils import override_settings

from nau_openedx_extensions.studio.session_gate import GATE_COOKIE_NAME, session_gate

CMS_ROOT_URL = "https://studio.example.com"
NAVIGATION_HEADERS = {
    "HTTP_SEC_FETCH_MODE": "navigate",
    "HTTP_X_FORWARDED_METHOD": "GET",
    "HTTP_X_FORWARDED_URI": "/authoring/course/course-v1:NOVA+PMBI+2026_T3?tab=1",
}


class SessionStoreDown:  # pylint: disable=too-few-public-methods
    """A user whose session can not be loaded."""

    @property
    def is_authenticated(self):
        """Fail like a user lazily loaded from a session store that is down."""
        raise ConnectionError("session store down")


@override_settings(CMS_ROOT_URL=CMS_ROOT_URL, LOGIN_URL="/login/", NAU_STUDIO_SESSION_GATE_ENABLED=True)
class SessionGateTest(SimpleTestCase):
    """
    Test the endpoint that sends a browser without a Studio session through the Studio login.
    """

    def gate(self, logged_in=False, cookies=None, without=(), **headers):
        """Call the endpoint like Traefik does, with the headers of a page navigation unless overridden."""
        headers = {**NAVIGATION_HEADERS, **headers}
        for name in without:
            del headers[name]
        request = RequestFactory().get("/nau-openedx-extensions/session-gate/", **headers)
        request.user = SimpleNamespace(is_authenticated=True) if logged_in else AnonymousUser()
        request.COOKIES.update(cookies or {})
        return session_gate(request)

    def test_redirects_a_navigation_without_a_session_to_the_login(self):
        """The browser is sent to the Studio login, which brings it back to the page it asked for."""
        response = self.gate()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            f"{CMS_ROOT_URL}/login/?next=%2Fauthoring%2Fcourse%2Fcourse-v1%3ANOVA%2BPMBI%2B2026_T3%3Ftab%3D1",
        )
        self.assertIn("no-store", response["Cache-Control"])
        cookie = response.cookies[GATE_COOKIE_NAME]
        self.assertTrue(cookie["secure"])
        self.assertTrue(cookie["httponly"])

    def test_the_cookie_is_not_secure_when_studio_is_served_over_http(self):
        """The secure flag follows the scheme of CMS_ROOT_URL."""
        with override_settings(CMS_ROOT_URL="http://studio.example.com"):
            response = self.gate()

        self.assertFalse(response.cookies[GATE_COOKIE_NAME]["secure"])

    def test_a_request_without_the_forwarded_method_is_a_get(self):
        """Traefik always sends the method, but a missing one is taken as GET."""
        self.assertEqual(self.gate(without=("HTTP_X_FORWARDED_METHOD",)).status_code, 302)

    def test_a_head_request_is_checked_like_a_get(self):
        """require_safe lets HEAD through to the check."""
        request = RequestFactory().head("/nau-openedx-extensions/session-gate/", **NAVIGATION_HEADERS)
        request.user = AnonymousUser()
        self.assertEqual(session_gate(request).status_code, 302)

    def test_lets_a_navigation_with_a_session_through(self):
        """A user who has a Studio session gets the page."""
        self.assertEqual(self.gate(logged_in=True).status_code, 200)

    def test_lets_other_requests_through(self):
        """Scripts, API calls and anything that is not a GET are not redirected."""
        for headers in (
            {"HTTP_SEC_FETCH_MODE": "no-cors"},
            {"HTTP_SEC_FETCH_MODE": "cors"},
            {"HTTP_X_FORWARDED_METHOD": "POST"},
        ):
            with self.subTest(headers=headers):
                self.assertEqual(self.gate(**headers).status_code, 200)

    def test_tells_a_navigation_by_accept_when_there_is_no_fetch_metadata(self):
        """Browsers that do not send Sec-Fetch-Mode are told by what they accept."""
        for accept, status in (("text/html,application/xhtml+xml", 302), ("*/*", 200)):
            with self.subTest(accept=accept):
                self.assertEqual(self.gate(without=("HTTP_SEC_FETCH_MODE",), HTTP_ACCEPT=accept).status_code, status)

    def test_does_not_redirect_twice_in_a_row(self):
        """A browser that comes back from the login without a session is let through, not redirected in a loop."""
        self.assertEqual(self.gate(cookies={GATE_COOKIE_NAME: "1"}).status_code, 200)

    def test_only_sends_the_browser_back_to_the_authoring_mfe(self):
        """The page to come back to is checked, whatever the forwarded headers say."""
        for uri in ("", "/course/course-v1:NOVA+PMBI+2026_T3", "//evil.example.com/authoring", "/authoringx",
                    "/authoring\\evil", "https://evil.example.com/authoring", "/authoring/a b", "/authoring\n"):
            with self.subTest(uri=uri):
                self.assertEqual(self.gate(HTTP_X_FORWARDED_URI=uri).status_code, 200)

    def test_the_kill_switch_lets_everything_through(self):
        """The gate does nothing when it is disabled."""
        with override_settings(NAU_STUDIO_SESSION_GATE_ENABLED=False):
            self.assertEqual(self.gate().status_code, 200)

    def test_fails_open_when_the_check_raises(self):
        """A problem in the check never keeps anyone out of the authoring MFE."""
        with patch("nau_openedx_extensions.studio.session_gate._is_page_navigation", side_effect=RuntimeError):
            with self.assertLogs("nau_openedx_extensions.studio.session_gate", level="ERROR"):
                self.assertEqual(self.gate().status_code, 200)

    def test_fails_open_when_the_user_can_not_be_loaded(self):
        """For instance when the session store is down."""
        request = RequestFactory().get("/nau-openedx-extensions/session-gate/", **NAVIGATION_HEADERS)
        request.user = SessionStoreDown()

        with self.assertLogs("nau_openedx_extensions.studio.session_gate", level="ERROR"):
            self.assertEqual(session_gate(request).status_code, 200)
