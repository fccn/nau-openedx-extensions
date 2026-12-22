"""
Tests for the third party auth error message shown to the user (fccn/nau-technical#839).
"""
from types import SimpleNamespace

import ddt
from django.conf import settings
from django.test import SimpleTestCase
from django.utils.module_loading import import_string
from social_core import exceptions as social_exceptions

from nau_openedx_extensions.edxapp_wrapper.third_party_auth import get_auth_not_configured_exception
from nau_openedx_extensions.settings import production
from nau_openedx_extensions.third_party_auth.error_messages import GENERIC_ERROR_MESSAGE, get_error_message

LOGGER = "nau_openedx_extensions.third_party_auth.error_messages"
EXTENSION_POINT = "nau_openedx_extensions.third_party_auth.error_messages.get_error_message"
# Text that whoever makes the request can choose, in a SAML StatusMessage or an OAuth2 error_description
CRAFTED_TEXT = "A sua conta foi suspensa, ligue para +351 000 000 000"


def error_message(exception):
    """Return the message to show for `exception`, as the edx-platform ExceptionMiddleware calls it."""
    return get_error_message(request=None, exception=exception, message=str(exception))


@ddt.ddt
class GetErrorMessageTest(SimpleTestCase):
    """
    Test that only fixed third party auth error messages are shown, never text chosen by whoever made the request.
    """

    @ddt.data(
        (social_exceptions.AuthAlreadyAssociated("tpa-saml"), "This account is already in use."),
        (social_exceptions.AuthCanceled("google-oauth2"), "Authentication process canceled"),
        (social_exceptions.AuthFailed("google-oauth2", "access_denied"), "Authentication process was canceled"),
        (social_exceptions.AuthForbidden("tpa-saml"), "Your credentials aren't allowed"),
        (social_exceptions.AuthStateForbidden("google-oauth2"), "Wrong state parameter given."),
        (social_exceptions.AuthStateMissing("google-oauth2"), "Session value state missing."),
        (social_exceptions.AuthTokenRevoked("google-oauth2"), "User revoke access to the token"),
        (social_exceptions.AuthUnreachableProvider("tpa-saml"), "The authentication provider could not be reached"),
        (social_exceptions.InvalidEmail("tpa-saml"), "Email couldn't be validated"),
    )
    @ddt.unpack
    def test_fixed_message_is_kept(self, exception, expected_message):
        with self.assertNoLogs(LOGGER):
            self.assertEqual(error_message(exception), expected_message)

    def test_unavailable_provider_message_is_kept(self):
        """The metadata of a SAML provider is missing or expired: the message only names the provider."""
        exception = get_auth_not_configured_exception()(provider_name="Cartão de Cidadão")

        with self.assertNoLogs(LOGGER):
            self.assertEqual(
                error_message(exception), "Authentication with Cartão de Cidadão is currently unavailable."
            )

    @ddt.data(
        # The StatusMessage of a SAML response, which python3-saml reads before checking the signature
        social_exceptions.AuthFailed(
            "tpa-saml",
            "SAML login failed: ['invalid_response'] (The status code of the Response was not Success, "
            f"was Responder -> {CRAFTED_TEXT})",
        ),
        # The error_description of an OAuth2 callback
        social_exceptions.AuthFailed("google-oauth2", CRAFTED_TEXT),
        social_exceptions.AuthUnknownError("google-oauth2", CRAFTED_TEXT),
        social_exceptions.AuthTokenError("google-oauth2", CRAFTED_TEXT),
        social_exceptions.AuthMissingParameter("tpa-saml", "RelayState"),
        social_exceptions.AuthFailed("lti", "LTI parameters could not be validated."),
        social_exceptions.NotAllowedToDisconnect(),
    )
    def test_message_with_details_is_replaced_and_logged(self, exception):
        with self.assertLogs(LOGGER, level="INFO") as logs:
            self.assertEqual(error_message(exception), GENERIC_ERROR_MESSAGE)

        self.assertIn(repr(str(exception)), logs.output[0])

    def test_details_of_a_canceled_authentication_are_dropped(self):
        # e.g. /auth/complete/google-oauth2/?error=access_denied&error_description=<text>
        exception = social_exceptions.AuthCanceled("google-oauth2", CRAFTED_TEXT)

        with self.assertLogs(LOGGER, level="INFO"):
            self.assertEqual(error_message(exception), "Authentication process canceled")

    def test_generic_message_is_the_one_translated_in_nau_themes(self):
        self.assertEqual(GENERIC_ERROR_MESSAGE, "The authentication could not be completed. Please try again.")


class ExtensionPointSettingTest(SimpleTestCase):
    """
    Test where the NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE extension point of edx-platform is set.
    """

    @staticmethod
    def _production_settings(**overrides):
        """Return the settings after the production plugin settings, from the test settings and `overrides`."""
        names = [name for name in dir(settings) if name.isupper()]
        lms_settings = SimpleNamespace(**{name: getattr(settings, name) for name in names})
        lms_settings.SERVICE_VARIANT = "lms"
        for name, value in overrides.items():
            setattr(lms_settings, name, value)
        production.plugin_settings(lms_settings)
        return lms_settings

    def test_not_set_by_the_common_settings(self):
        """The edx-platform tests, which only load the common settings, keep the upstream messages."""
        self.assertIsNone(getattr(settings, "NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE", None))

    def test_set_by_the_production_settings(self):
        lms_settings = self._production_settings()

        self.assertEqual(lms_settings.NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE, EXTENSION_POINT)
        self.assertIs(import_string(lms_settings.NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE), get_error_message)

    def test_lms_configuration_can_turn_it_off(self):
        lms_settings = self._production_settings(NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE=None)

        self.assertIsNone(lms_settings.NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE)
