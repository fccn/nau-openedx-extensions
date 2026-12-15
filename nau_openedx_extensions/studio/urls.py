"""
Studio URLs, under the ``nau-openedx-extensions/`` prefix of the CMS.
"""
from django.urls import path

from nau_openedx_extensions.studio.session_gate import session_gate

urlpatterns = [
    path("session-gate/", session_gate, name="session-gate"),
]
