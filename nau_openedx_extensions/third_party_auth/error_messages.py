"""
The third party auth error message shown to the user (fccn/nau-technical#839).

The third party auth ExceptionMiddleware of edx-platform saves the message of a third party auth error, which the
login page and the Account MFE show. For some errors social_core puts details from the request in that message: the
StatusMessage of a SAML response, which python3-saml reads before it checks the signature, or the error_description of
an OAuth2 callback. Users saw those details untranslated, and whoever crafts the request can choose them.

get_error_message is set as the NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE extension point of that middleware, a NAU patch in
fccn/openedx-platform. See docs/third_party_auth_error_messages.rst.
"""
import logging

from django.utils.translation import gettext_noop
from social_core.exceptions import (
    AuthAlreadyAssociated,
    AuthCanceled,
    AuthFailed,
    AuthForbidden,
    AuthStateForbidden,
    AuthStateMissing,
    AuthTokenRevoked,
    AuthUnreachableProvider,
    InvalidEmail,
)

from nau_openedx_extensions.edxapp_wrapper.third_party_auth import get_auth_not_configured_exception

log = logging.getLogger(__name__)

# The fixed social_core messages, shown as they are. nau-themes translates them.
SAFE_ERROR_MESSAGES = frozenset(str(exception) for exception in (
    AuthAlreadyAssociated(None),
    AuthCanceled(None),
    AuthFailed(None, "access_denied"),
    AuthForbidden(None),
    AuthStateForbidden(None),
    AuthStateMissing(None),
    AuthTokenRevoked(None),
    AuthUnreachableProvider(None),
    InvalidEmail(None),
))

# Shown instead of any other message. Like the social_core messages, it is saved in English and translated where it
# is shown, by the translation in nau-themes (force-translations.html): keep the two texts the same.
GENERIC_ERROR_MESSAGE = gettext_noop("The authentication could not be completed. Please try again.")


def get_error_message(request, exception, message):  # pylint: disable=unused-argument
    """
    Return the third party auth error message to show to the user, instead of `message`.

    The fixed social_core messages and the message of AuthNotConfigured, already translated and whose only detail is
    the provider name set by an administrator, are kept. The details of a canceled authentication are dropped. Any
    other message is replaced by GENERIC_ERROR_MESSAGE. A message that is not shown as it is gets logged.
    """
    if isinstance(exception, get_auth_not_configured_exception()):
        safe_message = message
    elif isinstance(exception, AuthCanceled):
        safe_message = str(AuthCanceled(None))
    elif message in SAFE_ERROR_MESSAGES:
        safe_message = message
    else:
        safe_message = GENERIC_ERROR_MESSAGE

    if safe_message != message:
        # repr, so the logged text can't forge log lines
        log.info("Third party auth error message replaced by %r: %r", safe_message, message)
    return safe_message
