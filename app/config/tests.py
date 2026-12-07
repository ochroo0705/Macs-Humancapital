from django.test import Client
from django.utils import translation


def test_mongolian_catalog_loads() -> None:
    with translation.override("mn"):
        assert translation.gettext("Return to site") == "Сайт руу буцах"
        assert translation.gettext("Log in") == "Нэвтрэх"  # from app/locale (copied from Django's admin catalogue, P4)


def test_mongolian_by_default_even_for_english_browser(client: Client) -> None:
    response = client.get("/login/", HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
    assert response.headers["Content-Language"] == "mn"
    assert "Нэвтрэх" in response.content.decode()


def test_language_switcher_choice_wins(client: Client) -> None:
    client.cookies["django_language"] = "en"
    response = client.get("/login/")
    assert response.headers["Content-Language"] == "en"
