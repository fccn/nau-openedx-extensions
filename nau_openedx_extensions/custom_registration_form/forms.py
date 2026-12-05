"""
Nau openedx extension custom forms module
"""
from __future__ import absolute_import, unicode_literals

from django.forms import ModelForm, ValidationError
from django.utils.translation import gettext as _

from nau_openedx_extensions.custom_registration_form.models import NauUserExtendedModel
from nau_openedx_extensions.utils.nif import is_nif_valid


class NauUserExtendedForm(ModelForm):
    """
    This form extends the user registration form
    """

    class Meta:
        model = NauUserExtendedModel
        fields = [
            "data_authorization",
            "cc_nif",
            "cc_nic",
            "cc_nic_check_digit",
            "cc_first_name",
            "cc_last_name",
            "cc_nationality",
            "cc_zip3",
            "cc_zip4",
            "cc_doc_number",
            "cc_birth_date",
            "nif",
            "employment_situation",
            "nuts",
            "cae4",
            "allow_newsletter",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["data_authorization"].error_messages = {
            "required": _("You must read and understood the Privacy Policy")
        }

    def clean_nif(self):
        """
        Reject an invalid NIF as an error of the form's nif field.

        The model field's NifValidator raises AccountValidationError, which the account
        settings API turns into a field error. During registration it would escape the
        form instead (forms only collect ValidationError) and make the registration fail
        with a 500. A field that fails here is left out of the model validation.
        """
        nif = self.cleaned_data.get("nif")
        if nif and not is_nif_valid(nif):
            raise ValidationError(_("Invalid NIF"), code="invalid_nif")
        return nif
