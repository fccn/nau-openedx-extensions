"""
Policy that keeps privileged accounts out of the partner SSO.

The partner SSO proves who the person is with an identification that the partner
holds, so whoever controls a partner token controls every account linked to that
partner. A privileged account must never be reachable that way, whether the link
was made through the SSO flow, the Django admin or a script, and whether the
account became privileged before or after it was linked.

This module is the single definition of "privileged", used by the SSO views and
the model.
"""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

PRIVILEGED_ACCOUNT_ERROR_CODE = "privileged_account"


def is_privileged_account(user):
    """Whether the account is a staff or a superuser account.

    It is the same definition that the platform uses for global staff.
    """
    return bool(getattr(user, "is_staff", False) or getattr(user, "is_superuser", False))


def ensure_not_privileged(user):
    """Raise a `ValidationError` when the account is privileged."""
    if is_privileged_account(user):
        raise ValidationError(
            _("Staff and superuser accounts can not be linked to a partner SSO."),
            code=PRIVILEGED_ACCOUNT_ERROR_CODE,
        )
