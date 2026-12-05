"""
Keep personal data out of the third-party-auth SAML debug logs.

When a SAML provider configuration has ``debug_mode`` on, edx-platform
(``common/djangoapps/third_party_auth/saml.py``) logs, at INFO, the full XML of
every SAML request and response together with the POSTed request data. For the
Cartão de Cidadão provider that is each citizen's name, civil ID number, NIF and
date of birth, and these logs are shipped and archived (fccn/nau-technical#1195).

This filter keeps those log lines but replaces the request data and the XML, so
turning ``debug_mode`` on can no longer leak personal data into the logs.
"""
import logging

SAML_LOGGER_NAME = "common.djangoapps.third_party_auth.saml"
DEBUG_MESSAGE_PREFIX = "SAML login %s for IdP %s. Data: %s. Next url %s. XML is:"
REDACTED = "<redacted by nau-openedx-extensions, fccn/nau-technical#1195>"


class RedactSamlDebugFilter(logging.Filter):
    """
    Replace the request data and the XML in the SAML debug_mode log records.
    """

    def filter(self, record):
        if (
            isinstance(record.msg, str)
            and record.msg.startswith(DEBUG_MESSAGE_PREFIX)
            and isinstance(record.args, tuple)
            and len(record.args) == 5
        ):
            action, idp_name, _request_data, next_url, _xml = record.args
            record.args = (action, idp_name, REDACTED, next_url, REDACTED)
        return True


def install():
    """
    Add the filter to the edx-platform SAML logger, once.
    """
    logger = logging.getLogger(SAML_LOGGER_NAME)
    if not any(isinstance(existing, RedactSamlDebugFilter) for existing in logger.filters):
        logger.addFilter(RedactSamlDebugFilter())
