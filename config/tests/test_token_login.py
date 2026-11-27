"""Exercise the native login contract using Django's isolated test database."""
from rest_framework.authtoken.models import Token
from rest_framework.test import APIRequestFactory

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from config.token_auth import TokenLoginView


class TokenLoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = APIRequestFactory()
        self.user = User.objects.create_user(username="duo-test", password="test-only-password")

    def login(self, **changes):
        data = {"username": "duo-test", "password": "test-only-password", **changes}
        request = self.factory.post("/api/api-token-auth/", data, format="json")
        return TokenLoginView.as_view()(request)

    def test_valid_credentials_reuse_token_and_disable_caching(self):
        first = self.login()
        second = self.login()
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data, {"token": Token.objects.get(user=self.user).key})
        self.assertEqual(first.data, second.data)
        self.assertEqual(Token.objects.count(), 1)
        self.assertIn("no-store", first["Cache-Control"])

    def test_wrong_password_does_not_issue_token(self):
        self.assertEqual(self.login(password="wrong").status_code, 400)
        self.assertFalse(Token.objects.exists())

    def test_inactive_user_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 400)
        self.assertFalse(Token.objects.exists())

    def test_missing_credentials_and_get(self):
        self.assertEqual(self.login(password="").status_code, 400)
        response = TokenLoginView.as_view()(self.factory.get("/api/api-token-auth/"))
        self.assertEqual(response.status_code, 405)

    def test_bad_authorization_header_does_not_block_password_login(self):
        request = self.factory.post("/api/api-token-auth/", {
            "username": "duo-test", "password": "test-only-password"
        }, format="json", HTTP_AUTHORIZATION="Token expired")
        self.assertEqual(TokenLoginView.as_view()(request).status_code, 200)

    def test_rate_limit_cannot_be_bypassed_with_forwarded_for(self):
        for attempt in range(11):
            request = self.factory.post("/api/api-token-auth/", {}, format="json",
                HTTP_X_REAL_IP="192.0.2.1", HTTP_X_FORWARDED_FOR=f"198.51.100.{attempt}")
            response = TokenLoginView.as_view()(request)
            self.assertEqual(response.status_code, 400 if attempt < 10 else 429)
        self.assertIn("Retry-After", response)
        request = self.factory.post("/api/api-token-auth/", {}, format="json", HTTP_X_REAL_IP="192.0.2.2")
        self.assertEqual(TokenLoginView.as_view()(request).status_code, 400)
