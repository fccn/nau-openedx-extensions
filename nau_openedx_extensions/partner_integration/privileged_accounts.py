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

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import router
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

PRIVILEGED_ACCOUNT_ERROR_CODE = "privileged_account"


def is_privileged_account(user):
    """Whether the account is a staff or a superuser account.

    It is the same definition that the platform uses for global staff.

    `request.user` is served from a cache that is only cleared by saves made in the web
    processes, so an account promoted from a shell, a management command or a task keeps
    its old flags there for days. The stored flags are therefore read from the primary
    database too, and the account is privileged if either says so.
    """
    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return True

    user_model = get_user_model()
    user_id = getattr(user, "pk", None)
    if user_id is None:
        return False

    return user_model.objects.using(router.db_for_write(user_model)).filter(
        Q(is_staff=True) | Q(is_superuser=True), pk=user_id,
    ).exists()


def ensure_not_privileged(user):
    """Raise a `ValidationError` when the account is privileged."""
    if is_privileged_account(user):
        raise ValidationError(
            _("Staff and superuser accounts can not be linked to a partner SSO."),
            code=PRIVILEGED_ACCOUNT_ERROR_CODE,
        )
