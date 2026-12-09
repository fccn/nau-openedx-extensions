"""
Tests for the redaction of the third_party_auth SAML debug logs.
"""
import logging

from django.test import SimpleTestCase

from nau_openedx_extensions.utils import saml_debug_logs
from nau_openedx_extensions.utils.saml_debug_logs import REDACTED, SAML_LOGGER_NAME, RedactSamlDebugFilter

DEBUG_MESSAGE = "SAML login %s for IdP %s. Data: %s. Next url %s. XML is:\n%s"


def _record(msg, args):
    return logging.LogRecord(SAML_LOGGER_NAME, logging.INFO, "saml.py", 190, msg, args, None)


class RedactSamlDebugFilterTest(SimpleTestCase):
    """
    The SAML debug_mode log line must not carry the request data or the XML.
    """

    def test_redacts_request_data_and_xml(self):
        record = _record(DEBUG_MESSAGE, (
            "response", "cccmd", {"SAMLResponse": "PHNhbWw+"}, "/dashboard",
            "<saml2:AttributeValue>123456789</saml2:AttributeValue>",
        ))
        self.assertTrue(RedactSamlDebugFilter().filter(record))
        message = record.getMessage()
        self.assertNotIn("123456789", message)
        self.assertNotIn("PHNhbWw+", message)
        self.assertIn("SAML login response for IdP cccmd", message)
        self.assertIn("Next url /dashboard", message)
        self.assertEqual(message.count(REDACTED), 2)

    def test_leaves_other_records_alone(self):
        record = _record("[THIRD_PARTY_AUTH] SAML attribute value not found. %s", ("urn:oid:x",))
        self.assertTrue(RedactSamlDebugFilter().filter(record))
        self.assertEqual(record.args, ("urn:oid:x",))

    def test_install_is_idempotent_and_applies_to_the_saml_logger(self):
        logger = logging.getLogger(SAML_LOGGER_NAME)
        saml_debug_logs.install()
        saml_debug_logs.install()
        filters = [f for f in logger.filters if isinstance(f, RedactSamlDebugFilter)]
        self.assertEqual(len(filters), 1)
        record = logger.makeRecord(
            SAML_LOGGER_NAME, logging.INFO, "saml.py", 190, DEBUG_MESSAGE,
            ("request", "cccmd", {}, "/", "<samlp:AuthnRequest/>"), None,
        )
        self.assertTrue(logger.filter(record))
        self.assertNotIn("AuthnRequest", record.getMessage())
