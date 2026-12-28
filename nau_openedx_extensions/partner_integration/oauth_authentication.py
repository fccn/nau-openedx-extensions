"""Implementation of OAuth authentication for PartnerAPIClient using JWT."""
import logging
from datetime import timedelta

import jwt
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication
from rest_framework.permissions import BasePermission
from rest_framework_jwt.settings import api_settings as jwt_api_settings

from .models import PartnerAPIClient

logger = logging.getLogger(__name__)

PARTNER_TOKEN_TYPE = "partner"
DEFAULT_PARTNER_TOKEN_AUDIENCE = "nau-partner-api"


class IsAuthenticatedPartnerAPIClient(BasePermission):
    """
    Allows access only to authenticated `PartnerAPIClient`s.
    """

    def has_permission(self, request, view):
        return bool(request.partner_client and request.partner_client.is_authenticated)


class ClientJWTAuthentication(BaseAuthentication):
    """
    JWT authentication for PartnerAPIClient.

    It deliberately does not extend the Open edX `JwtAuthentication`: that class makes the platform
    treat the view as a user API, and validate the token as a user token.
    """

    def authenticate_header(self, request):
        """Makes failed authentications answer 401, as the Open edX JWT authentication does."""
        return f'{jwt_api_settings.JWT_AUTH_HEADER_PREFIX} realm="api"'

    def authenticate(self, request):
        """
        Authenticate a client using JWT from Authorization header or cookies.
        """
        try:
            raw_token = self.get_token_from_request(request)
            if raw_token is None:
                raise exceptions.AuthenticationFailed("Missing token")

            client = self.validate_token_data_and_return_client(raw_token)
            request.partner_client = client

            return (AnonymousUser(), raw_token)
        except Exception as e:
            raise e

    def validate_token_data_and_return_client(self, token):
        """this method decodes the token and returns the `PartnerAPIClient`"""
        try:
            token_data = self.decode_token(token)
            client_id = token_data.get("partner_client_id")
            client = PartnerAPIClient.objects.get(id=client_id, is_active=True)
            return client
        except (PartnerAPIClient.DoesNotExist, ValueError, TypeError) as e:
            logger.error("ClientJWTAuthentication: Invalid client ID provided in token.")
            raise exceptions.AuthenticationFailed("Invalid client") from e
        except Exception as e:
            raise e

    @staticmethod
    def get_partner_audience():
        """Audience of the partner tokens, distinct from the audience of the Open edX user tokens."""
        return getattr(settings, "JWT_PARTNER_AUDIENCE", DEFAULT_PARTNER_TOKEN_AUDIENCE)

    @classmethod
    def decode_token(cls, raw_token):
        """
        Decode and verify a partner JWT.

        The Open edX decode handler is not used because it only accepts the audience of the user
        tokens. Partner tokens must carry their own audience and the partner token type, so a user
        token is never accepted here, and a partner token is never accepted by the user APIs.
        """
        try:
            payload = jwt.decode(
                raw_token,
                key=jwt_api_settings.JWT_SECRET_KEY,
                algorithms=["HS256"],
                audience=cls.get_partner_audience(),
                issuer=settings.JWT_AUTH.get("JWT_ISSUER"),
                options={"require": ["exp", "iat", "aud", "iss"]},
                leeway=jwt_api_settings.JWT_LEEWAY,
            )
            if payload.get("token_type") != PARTNER_TOKEN_TYPE:
                raise jwt.InvalidTokenError("The token is not a partner token.")
        except Exception as e:
            logger.error("ClientJWTAuthentication: Invalid token provided.", exc_info=e)
            raise exceptions.AuthenticationFailed("Invalid token, renew the authentication and try again.")

        return payload

    @classmethod
    def get_token_from_request(cls, request):
        """
        Return JWT from Authorization header or cookies.
        """
        token = request.headers.get("Authorization")
        if token:
            parts = token.split()
            if len(parts) == 2 and parts[0] == "Bearer":
                return parts[1]

        return None

    @classmethod
    def issue_client_jwt(cls, client):
        """
        Issue a JWT for PartnerAPIClient.

        It has its own audience and token type, and no user claims, so the Open edX user APIs do
        not accept it. It is only valid for `ClientJWTAuthentication`.
        """
        expiration_seconds = getattr(settings, "JWT_PARTNER_CLIENT_EXPIRATION", 7200)
        now = timezone.now()
        payload = {
            "partner_client_id": str(client.id),
            "token_type": PARTNER_TOKEN_TYPE,
            "exp": now + timedelta(seconds=expiration_seconds),
            "iat": now,
            "iss": settings.JWT_AUTH.get("JWT_ISSUER"),
            "aud": cls.get_partner_audience(),
        }

        token = jwt_api_settings.JWT_ENCODE_HANDLER(payload)
        return token
