"""
Lists, and optionally deletes, the partner SSO links of staff and superuser accounts.

Privileged accounts must not be linked to a partner SSO. New links are refused, but
links that existed before that rule, or of accounts promoted after being linked, are
not removed automatically: removing a link may break a partner integration, so it is
a decision of an operator.

    python manage.py lms audit_privileged_sso_links
    python manage.py lms audit_privileged_sso_links --delete
"""
from django.core.management.base import BaseCommand
from django.db.models import Q

from nau_openedx_extensions.partner_integration.models import SSOPartnerIntegration


class Command(BaseCommand):
    """Audits the partner SSO links of privileged accounts."""

    help = "Lists the partner SSO links of staff and superuser accounts, and deletes them with --delete"

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete",
            action="store_true",
            help="Delete the listed links. Without it, the command only lists them.",
        )

    def handle(self, *args, **options):
        links = SSOPartnerIntegration.objects.filter(
            Q(user__is_staff=True) | Q(user__is_superuser=True)
        ).select_related("user", "partner_client").order_by("partner_client__name", "user__username")

        for link in links:
            roles = ", ".join(
                role for role, active in (("staff", link.user.is_staff), ("superuser", link.user.is_superuser))
                if active
            )
            self.stdout.write(
                f"link={link.id} partner={link.partner_client.name} user={link.user.username} "
                f"user_id={link.user_id} roles={roles} created_at={link.created_at} updated_at={link.updated_at}"
            )

        total = len(links)
        if not options["delete"]:
            self.stdout.write(f"{total} privileged link(s) found. Run with --delete to remove them.")
            return

        for link in links:
            link.delete()

        self.stdout.write(f"{total} privileged link(s) deleted.")
