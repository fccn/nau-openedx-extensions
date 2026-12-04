"""
Tests that keep privileged accounts out of the partner SSO, and that require the
logged in user to confirm a new link. See https://github.com/fccn/nau-technical/issues/1170.
"""
import time
from contextlib import contextmanager
from io import StringIO
from unittest.mock import patch

from common.djangoapps.student.tests.factories import UserFactory
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.forms import modelform_factory
from django.test import Client, TransactionTestCase
from oauth2_provider.models import get_application_model
from rest_framework.test import APIClient

from nau_openedx_extensions.partner_integration.admin import SSOPartnerIntegrationAdmin
from nau_openedx_extensions.partner_integration.factories import SSOPartnerIntegrationFactory
from nau_openedx_extensions.partner_integration.models import SSOPartnerIntegration
from nau_openedx_extensions.partner_integration.privileged_accounts import is_privileged_account
from nau_openedx_extensions.partner_integration.tests.test_sso_hardening import (
    AUTHORIZE_ENDPOINT,
    CALLBACK_URI,
    CONFIRM_ENDPOINT,
    DEFAULT_NAU_URI,
    MANAGE_ENDPOINT,
    create_partner_client,
    issue_token,
)
from nau_openedx_extensions.partner_integration.views import SSO_PENDING_LINK_SESSION_KEY

Application = get_application_model()

PASSWORD = "correct_password"
REFUSED_URL = f"{CALLBACK_URI}/?error=sso_link_refused"


class PrivilegedSSOTestCase(TransactionTestCase):
    """Base with a partner client, its OAuth application, and helpers for the SSO requests."""

    def setUp(self):
        self.partner_client = create_partner_client()
        self.jwt_token = issue_token(self.partner_client)
        self.app = Application.objects.create(
            name=self.partner_client.name,
            client_type=Application.CLIENT_CONFIDENTIAL,
            authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE,
            redirect_uris=CALLBACK_URI,
        )
        self.learner = UserFactory.create(username="learner", password=PASSWORD)

    def promote(self, user, **roles):
        """Makes the account privileged after the fact, as a promotion of an already linked user would."""
        for role, value in roles.items():
            setattr(user, role, value)
        user.save()

    def authorize(self, external_user_id, client=None):
        return (client or self.client).get(AUTHORIZE_ENDPOINT, {
            "client_id": self.app.client_id,
            "external_user_id": external_user_id,
            "jwt_token": self.jwt_token,
        })

    def login(self, user, client=None):
        self.assertTrue((client or self.client).login(username=user.username, password=PASSWORD))

    def nonce(self, client=None):
        return (client or self.client).session[SSO_PENDING_LINK_SESSION_KEY]["nonce"]

    def assert_not_logged_in(self, client=None):
        self.assertNotIn("_auth_user_id", (client or self.client).session)

    def assert_no_links(self):
        self.assertFalse(SSOPartnerIntegration.objects.exists())


class TestPrivilegedAccountsAreNotLoggedIn(PrivilegedSSOTestCase):
    """An existing link of a privileged account never logs it in."""

    def link_and_promote(self, **roles):
        link = SSOPartnerIntegrationFactory.create(
            user=self.learner, partner_client=self.partner_client, external_user_id="123456789")
        self.promote(self.learner, **roles)

        return link

    def test_a_staff_account_is_not_logged_in_through_its_link(self):
        link = self.link_and_promote(is_staff=True)

        response = self.authorize("123456789")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, REFUSED_URL)
        self.assert_not_logged_in()
        self.assertEqual(list(SSOPartnerIntegration.objects.all()), [link])

    def test_a_superuser_account_is_not_logged_in_through_its_link(self):
        self.link_and_promote(is_superuser=True)

        response = self.authorize("123456789")

        self.assertEqual(response.url, REFUSED_URL)
        self.assert_not_logged_in()

    def test_the_refusal_carries_no_account_data(self):
        """The partner sees the same answer whatever the role is, and the URL carries no user data."""
        self.link_and_promote(is_staff=True)

        response = self.authorize("123456789")

        self.assertNotIn("learner", response.url)
        self.assertNotIn("staff", response.url)
        self.assertEqual(response.url, REFUSED_URL)

    def test_an_open_session_of_the_privileged_account_is_not_used_to_authorize_the_partner(self):
        self.link_and_promote(is_staff=True)
        self.login(self.learner)

        response = self.authorize("123456789")

        self.assertEqual(response.url, REFUSED_URL)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.learner.id))
        self.assertNotIn(SSO_PENDING_LINK_SESSION_KEY, self.client.session)

    def test_a_learner_link_keeps_logging_in_the_learner(self):
        SSOPartnerIntegrationFactory.create(
            user=self.learner, partner_client=self.partner_client, external_user_id="123456789")

        response = self.authorize("123456789")

        self.assertEqual(response.url, f"{CALLBACK_URI}/?nau_user=learner&external_user_id=123456789")
        self.assertEqual(response.wsgi_request.user, self.learner)


class TestPrivilegedAccountsAreNotLinked(PrivilegedSSOTestCase):
    """A privileged account is not linked, by the SSO flow or by any other way."""

    def test_a_staff_account_with_a_session_is_not_linked(self):
        for roles in ({"is_staff": True}, {"is_superuser": True}, {"is_staff": True, "is_superuser": True}):
            with self.subTest(roles=roles):
                user = UserFactory.create(password=PASSWORD, **roles)
                client = Client()
                self.login(user, client)

                response = self.authorize("987654321", client)

                self.assertEqual(response.url, REFUSED_URL)
                self.assertNotIn(SSO_PENDING_LINK_SESSION_KEY, client.session)
                self.assertEqual(client.get(CONFIRM_ENDPOINT).status_code, 302)
                self.assert_no_links()

    def test_the_model_refuses_to_save_a_privileged_account(self):
        for roles in ({"is_staff": True}, {"is_superuser": True}):
            with self.subTest(roles=roles):
                user = UserFactory.create(**roles)

                with self.assertRaises(ValidationError):
                    SSOPartnerIntegrationFactory.create(user=user, partner_client=self.partner_client)

                self.assert_no_links()

    def test_the_model_refuses_to_keep_a_link_once_the_account_is_privileged(self):
        link = SSOPartnerIntegrationFactory.create(user=self.learner, partner_client=self.partner_client)
        self.promote(self.learner, is_staff=True)
        link.refresh_from_db()
        link.external_user_id = "changed"

        with self.assertRaises(ValidationError):
            link.save()

    def test_the_model_validation_refuses_a_privileged_account(self):
        self.promote(self.learner, is_superuser=True)
        link = SSOPartnerIntegration(user=self.learner, partner_client=self.partner_client, external_user_id="1")

        with self.assertRaises(ValidationError) as context:
            link.full_clean()

        self.assertEqual(context.exception.error_dict["__all__"][0].code, "privileged_account")

    def test_the_admin_form_refuses_a_privileged_account(self):
        staff = UserFactory.create(is_staff=True)
        form_class = modelform_factory(
            SSOPartnerIntegration, fields=SSOPartnerIntegrationAdmin.fieldsets[0][1]["fields"])

        form = form_class({"partner_client": self.partner_client.pk, "user": staff.pk, "external_user_id": "1"})
        self.assertFalse(form.is_valid())
        self.assertIn("Staff and superuser accounts", str(form.errors))

        form = form_class({"partner_client": self.partner_client.pk, "user": self.learner.pk, "external_user_id": "1"})
        self.assertTrue(form.is_valid())

    def test_the_admin_lists_filters_for_privileged_links(self):
        self.assertIn("user__is_staff", SSOPartnerIntegrationAdmin.list_filter)
        self.assertIn("user__is_superuser", SSOPartnerIntegrationAdmin.list_filter)

    def test_the_management_endpoint_does_not_keep_a_privileged_link_alive_but_can_remove_it(self):
        link = SSOPartnerIntegrationFactory.create(
            user=self.learner, partner_client=self.partner_client, external_user_id="123456789")
        self.promote(self.learner, is_staff=True)
        partner_api = APIClient()
        partner_api.credentials(HTTP_AUTHORIZATION=f"Bearer {self.jwt_token}")

        response = partner_api.patch(
            MANAGE_ENDPOINT, {"external_user_id": "123456789", "new_external_user_id": "other"}, format="json")
        self.assertEqual(response.status_code, 403)
        link.refresh_from_db()
        self.assertEqual(link.external_user_id, "123456789")

        response = partner_api.delete(MANAGE_ENDPOINT, {"external_user_id": "123456789"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assert_no_links()

    def test_the_privileged_definition(self):
        self.assertFalse(is_privileged_account(self.learner))
        self.assertFalse(is_privileged_account(UserFactory.create(is_active=False)))
        self.assertTrue(is_privileged_account(UserFactory.create(is_staff=True)))
        self.assertTrue(is_privileged_account(UserFactory.create(is_superuser=True)))


class TestLinkConfirmation(PrivilegedSSOTestCase):
    """A new link needs the POST of the logged in user."""

    def start(self, client=None, external_user_id="123456789"):
        """Opens the SSO URL as the logged in user would, returning the pending response."""
        client = client or self.client
        self.login(self.learner, client)

        return self.authorize(external_user_id, client)

    def test_opening_the_sso_url_does_not_create_a_link(self):
        response = self.start()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, CONFIRM_ENDPOINT)
        self.assert_no_links()

    def test_the_confirmation_page_asks_the_user_and_carries_csrf_and_nonce(self):
        self.start()

        response = self.client.get(CONFIRM_ENDPOINT)

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(self.partner_client.name, content)
        self.assertIn("learner", content)
        self.assertIn(self.nonce(), content)
        self.assertIn('name="csrfmiddlewaretoken"', content)
        self.assertIn('method="post"', content)
        self.assert_no_links()

    def test_the_user_confirms_and_the_link_is_created(self):
        self.start()

        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": self.nonce(), "action": "confirm"})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, f"{CALLBACK_URI}/?nau_user=learner&external_user_id=123456789")
        link = SSOPartnerIntegration.objects.get()
        self.assertEqual((link.user, link.partner_client, link.external_user_id),
                         (self.learner, self.partner_client, "123456789"))

    def test_the_post_needs_a_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        self.start(client)
        client.get(CONFIRM_ENDPOINT)
        nonce = self.nonce(client)

        response = client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})
        self.assertEqual(response.status_code, 403)
        self.assert_no_links()

        response = client.post(CONFIRM_ENDPOINT, {
            "nonce": nonce,
            "action": "confirm",
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SSOPartnerIntegration.objects.count(), 1)

    def test_the_post_needs_the_nonce_of_the_pending_request(self):
        self.start()

        for data in ({"action": "confirm"}, {"nonce": "guess", "action": "confirm"}):
            with self.subTest(data=data):
                response = self.client.post(CONFIRM_ENDPOINT, data)

                self.assertEqual(response.url, DEFAULT_NAU_URI)
                self.assert_no_links()

    def test_the_post_without_a_pending_request_does_nothing(self):
        self.login(self.learner)

        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": "x", "action": "confirm"})

        self.assertEqual(response.url, DEFAULT_NAU_URI)
        self.assert_no_links()

    def test_the_confirmation_can_not_be_replayed(self):
        self.start()
        nonce = self.nonce()
        self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})
        SSOPartnerIntegration.objects.all().delete()

        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})

        self.assertEqual(response.url, DEFAULT_NAU_URI)
        self.assert_no_links()

    def test_the_pending_request_expires(self):
        self.start()
        nonce = self.nonce()

        with patch("nau_openedx_extensions.partner_integration.views.time.time", return_value=time.time() + 601):
            self.assertEqual(self.client.get(CONFIRM_ENDPOINT).url, DEFAULT_NAU_URI)
            response = self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})

        self.assertEqual(response.url, DEFAULT_NAU_URI)
        self.assert_no_links()

    def test_the_pending_request_belongs_to_the_user_that_started_it(self):
        self.start()
        nonce = self.nonce()
        other_user = UserFactory.create(username="other", password=PASSWORD)
        # Same browser session carrying the pending request, now owned by another account.
        session = self.client.session
        session["_auth_user_id"] = str(other_user.id)
        session.save()

        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})

        self.assertFalse(getattr(response, "url", "").startswith(CALLBACK_URI))
        self.assert_no_links()

    def test_an_anonymous_user_can_not_use_the_confirmation(self):
        self.assertEqual(self.client.get(CONFIRM_ENDPOINT).url, DEFAULT_NAU_URI)
        self.assertEqual(self.client.post(CONFIRM_ENDPOINT, {"nonce": "x"}).url, DEFAULT_NAU_URI)
        self.assert_no_links()

    def test_the_user_can_cancel(self):
        self.start()

        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": self.nonce(), "action": "cancel"})

        self.assertEqual(response.url, f"{CALLBACK_URI}/?error=sso_link_cancelled")
        self.assertNotIn(SSO_PENDING_LINK_SESSION_KEY, self.client.session)
        self.assert_no_links()

    def test_an_account_promoted_while_the_confirmation_is_pending_is_not_linked(self):
        self.start()
        nonce = self.nonce()
        self.promote(self.learner, is_staff=True)

        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})

        self.assertEqual(response.url, REFUSED_URL)
        self.assert_no_links()

    def test_a_partner_deactivated_while_the_confirmation_is_pending_is_not_linked(self):
        self.start()
        nonce = self.nonce()
        self.partner_client.is_active = False
        self.partner_client.save()

        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})

        self.assertEqual(response.url, DEFAULT_NAU_URI)
        self.assert_no_links()

    def test_the_confirmation_only_accepts_get_and_post(self):
        self.start()

        for method in ("put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(CONFIRM_ENDPOINT).status_code, 405, method)

    def test_a_link_claimed_in_between_is_reported_as_a_conflict(self):
        self.start()
        other_user = UserFactory.create(username="other")
        SSOPartnerIntegrationFactory.create(
            user=other_user, partner_client=self.partner_client, external_user_id="123456789")
        # The identifier was claimed after the learner started, so only the unique constraint catches it.
        response = self.client.post(CONFIRM_ENDPOINT, {"nonce": self.nonce(), "action": "confirm"})

        self.assertEqual(response.url, f"{CALLBACK_URI}/?error=sso_link_conflict")
        self.assertEqual(SSOPartnerIntegration.objects.get().user, other_user)


class TestPromotionOutsideTheWebProcess(PrivilegedSSOTestCase):
    """
    The LMS serves `request.user` from a cache that only saves made in the web processes
    clear. An account promoted from a shell, a management command or a task keeps its old
    flags there while the database already has the new ones.
    """

    @contextmanager
    def promoted_behind_the_cache(self, **roles):
        """Promotes the learner in the database while the requests keep getting the old user."""
        user_model = get_user_model()
        stale_user = user_model.objects.get(pk=self.learner.pk)
        user_model.objects.filter(pk=self.learner.pk).update(**roles)

        with patch.object(user_model, "get_cached", create=True, return_value=stale_user):
            yield stale_user

    def test_the_new_link_of_an_account_promoted_outside_the_web_process_is_refused(self):
        self.login(self.learner)

        with self.promoted_behind_the_cache(is_staff=True):
            response = self.authorize("987654321")

        self.assertFalse(response.wsgi_request.user.is_staff)
        self.assertEqual(response.url, REFUSED_URL)
        self.assertNotIn(SSO_PENDING_LINK_SESSION_KEY, self.client.session)
        self.assert_no_links()

    def test_the_confirmation_page_of_an_account_promoted_while_pending_is_not_shown(self):
        self.login(self.learner)
        self.authorize("987654321")

        with self.promoted_behind_the_cache(is_superuser=True):
            response = self.client.get(CONFIRM_ENDPOINT)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, DEFAULT_NAU_URI)
        self.assertNotIn(SSO_PENDING_LINK_SESSION_KEY, self.client.session)

    def test_the_confirmation_of_an_account_promoted_while_pending_is_refused(self):
        self.login(self.learner)
        self.authorize("987654321")
        nonce = self.nonce()

        with self.promoted_behind_the_cache(is_staff=True):
            response = self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})

        self.assertEqual(response.url, REFUSED_URL)
        self.assert_no_links()

    def test_the_model_refuses_a_stale_user_object(self):
        with self.promoted_behind_the_cache(is_staff=True) as stale_user:
            self.assertFalse(stale_user.is_staff)

            with self.assertRaises(ValidationError):
                SSOPartnerIntegration.objects.create(
                    user=stale_user, partner_client=self.partner_client, external_user_id="1")

        self.assert_no_links()

    def test_a_stale_user_is_not_a_reason_to_refuse_a_learner(self):
        self.login(self.learner)
        self.authorize("987654321")
        nonce = self.nonce()

        with self.promoted_behind_the_cache():
            response = self.client.post(CONFIRM_ENDPOINT, {"nonce": nonce, "action": "confirm"})

        self.assertEqual(response.url, f"{CALLBACK_URI}/?nau_user=learner&external_user_id=987654321")


class TestAuditPrivilegedSSOLinks(PrivilegedSSOTestCase):
    """The command that finds links created before the rule existed."""

    def setUp(self):
        super().setUp()
        self.staff_link = SSOPartnerIntegrationFactory.create(
            user=self.learner, partner_client=self.partner_client, external_user_id="1")
        self.promote(self.learner, is_superuser=True)
        self.learner_link = SSOPartnerIntegrationFactory.create(
            user=UserFactory.create(username="regular"), partner_client=self.partner_client, external_user_id="2")

    def run_command(self, *args):
        out = StringIO()
        call_command("audit_privileged_sso_links", *args, stdout=out)

        return out.getvalue()

    def test_it_only_lists_by_default(self):
        output = self.run_command()

        self.assertIn("user=learner", output)
        self.assertIn("roles=superuser", output)
        self.assertNotIn("user=regular", output)
        self.assertIn("1 privileged link(s) found", output)
        self.assertEqual(SSOPartnerIntegration.objects.count(), 2)

    def test_it_deletes_only_the_privileged_links_when_asked(self):
        output = self.run_command("--delete")

        self.assertIn("1 privileged link(s) deleted", output)
        self.assertEqual(list(SSOPartnerIntegration.objects.all()), [self.learner_link])
