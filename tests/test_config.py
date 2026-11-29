"""Testy konfiguracji: URL bazy budowany ze zmiennych, hasło nie wycieka w repr."""

from app.config import Settings


def test_database_url_escapes_special_characters():
    settings = Settings(postgres_password="p@ss:/word", postgres_host="db", postgres_port=5433)
    url = settings.database_url
    assert url.host == "db"
    assert url.port == 5433
    assert url.password == "p@ss:/word"
    # render z ukrytym hasłem nie zawiera hasła
    assert "p@ss" not in url.render_as_string(hide_password=True)


def test_password_not_visible_in_settings_repr():
    settings = Settings(postgres_password="sekret-testowy")
    assert "sekret-testowy" not in repr(settings)


def test_default_timezone_is_warsaw():
    settings = Settings(postgres_password="x")
    assert settings.tz.key == "Europe/Warsaw"
