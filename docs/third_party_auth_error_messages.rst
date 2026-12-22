Third party auth error messages (LMS)
=====================================

When a third party login or account link fails (Cartão de Cidadão, RCTSaai, Google, Facebook, ...), the
``ExceptionMiddleware`` of edx-platform saves an error message, which the login page shows under "Error Details" and
the Account MFE shows in a red alert (fccn/nau-technical#839).

For some errors social_core puts details from the request in that message, for example
``Authentication failed: SAML login failed: ['invalid_response'] (... -> <StatusMessage>)`` for a SAML response, or
``Authentication failed: <error_description>`` for an OAuth2 callback. Users saw those details untranslated, and
whoever crafts the request can choose that text: python3-saml reads the status of a SAML response before it checks the
signature, and the OAuth2 ``error_description`` comes in the callback URL.

What it does
------------

``third_party_auth.error_messages.get_error_message`` is set as the ``NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE`` extension
point of that middleware, a NAU patch in fccn/openedx-platform. It decides which message is saved:

* The fixed social_core messages are kept: already linked, canceled, forbidden, invalid or missing state, revoked
  token, unreachable provider and invalid email. nau-themes translates them.
* ``Authentication with <provider> is currently unavailable.`` (``AuthNotConfigured``, the metadata of a SAML provider
  is missing or expired) is kept. It is already translated, and its only detail is the provider name.
* A canceled authentication always shows ``Authentication process canceled``, without the details the provider sends.
* Any other message is replaced by ``The authentication could not be completed. Please try again.``. It is
  translated in nau-themes (``force-translations.html``), so the two texts must stay the same.

The "already linked" message keeps naming the provider on the Account page, because the edx-platform view that does it
matches the fixed social_core message.

Finding the original message
----------------------------

A replaced message is logged at ``INFO`` by ``nau_openedx_extensions.third_party_auth.error_messages``::

    Third party auth error message replaced by 'The authentication could not be completed. Please try again.': "Authentication failed: ..."

The LMS log line also has the user id (``[user <id>]``) and the IP (``[ip <ip>]``). A failed link on the Account page
has the user id; a failed login has no user yet, so search by IP and time.

Configuration
-------------

``NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE``
    Not set by ``settings/common.py``, so that the edx-platform tests, which only load the common settings, keep the
    upstream messages. ``settings/production.py``, which stage, production and the tutor dev LMS load, sets it to
    ``nau_openedx_extensions.third_party_auth.error_messages.get_error_message`` unless the LMS configuration already
    sets it. Set it to ``null`` in the LMS configuration to show the original messages again.

``NAU_THIRD_PARTY_AUTH_MODULE``
    Default: ``'nau_openedx_extensions.edxapp_wrapper.backends.third_party_auth_t_v1'``. The backend for the
    edx-platform third party auth module.
