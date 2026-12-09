import pytest

pytestmark = pytest.mark.django_db

@pytest.mark.parametrize(
    ("password", "ok"),
    [("Abcdefg1", True), ("abcdefg1", False), ("ABCDEFG1", False), ("Abcdefgh", False), ("Abcde1", False)],
)
def test_password_rule(password: str, ok: bool) -> None:
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    try:
        validate_password(password)
    except ValidationError:
        assert not ok
    else:
        assert ok


def test_temp_password_meets_rule() -> None:
    from accounts.passwords import temp_password
    from django.contrib.auth.password_validation import validate_password

    for _ in range(50):
        validate_password(temp_password())
