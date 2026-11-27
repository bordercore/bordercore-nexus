"""Password-to-token login for Bordercore's native clients."""
from typing import Any

from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.request import Request
from rest_framework.throttling import SimpleRateThrottle

from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters


class TokenLoginThrottle(SimpleRateThrottle):
    scope = "token_login"
    rate = "10/min"

    def get_cache_key(self, request: Request, view: Any) -> str:
        # Production nginx overwrites X-Real-IP with the actual client address.
        # Do not trust a client-supplied X-Forwarded-For chain for login limits.
        ident = request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")
        return self.cache_format % {"scope": self.scope, "ident": ident}


@method_decorator(never_cache, name="dispatch")
@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class TokenLoginView(ObtainAuthToken):
    """Validate active-user credentials and return their existing DRF token."""

    authentication_classes = ()
    throttle_classes = (TokenLoginThrottle,)
