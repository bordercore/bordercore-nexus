import pytest

from django.urls import reverse

pytestmark = [pytest.mark.django_db]


def test_requires_login(client):
    response = client.get(reverse("homepage:design_system"))

    assert response.status_code == 302
    assert "login" in response["Location"]


def test_lists_all_six_themes(authenticated_client):
    _, client = authenticated_client()

    response = client.get(reverse("homepage:design_system"))

    assert response.status_code == 200
    config = response.context["design_system_config"]
    assert {theme["id"] for theme in config["themes"]} == {
        "dark", "light", "purple", "cyberpunk", "nebula", "cobalt-abyss"
    }
    assert config["currentTheme"]
    assert 'id="design-system-config"' in response.content.decode()
