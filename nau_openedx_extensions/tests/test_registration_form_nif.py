"""
Tests for the NIF field of the registration extension form.
"""
from django.test import TestCase

from nau_openedx_extensions.custom_registration_form.forms import NauUserExtendedForm


class NauUserExtendedFormNifTest(TestCase):
    """
    The registration form must report an invalid NIF as a form error, not raise.
    """

    @staticmethod
    def _form(**data):
        return NauUserExtendedForm(data={"data_authorization": True, **data})

    def test_invalid_nif_is_a_field_error(self):
        form = self._form(nif="123456780")
        self.assertFalse(form.is_valid())
        self.assertEqual(list(form.errors), ["nif"])
        self.assertTrue(form.has_error("nif", code="invalid_nif"))

    def test_valid_nif_is_accepted(self):
        form = self._form(nif="123456789")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["nif"], "123456789")

    def test_empty_nif_is_accepted(self):
        for value in ("", None):
            with self.subTest(nif=value):
                form = self._form(**({} if value is None else {"nif": value}))
                self.assertTrue(form.is_valid(), form.errors)

    def test_non_numeric_nif_is_a_field_error(self):
        form = self._form(nif="12345678A")
        self.assertFalse(form.is_valid())
        self.assertTrue(form.has_error("nif", code="invalid_nif"))
