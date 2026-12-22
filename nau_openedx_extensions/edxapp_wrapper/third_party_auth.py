"""
Third party auth backend abstraction.
"""

from importlib import import_module

from django.conf import settings


def get_auth_not_configured_exception():
    """
    Wrapper for `common.djangoapps.third_party_auth.models.AuthNotConfigured` in edx-platform.
    """
    backend = import_module(settings.NAU_THIRD_PARTY_AUTH_MODULE)
    return backend.AuthNotConfigured
