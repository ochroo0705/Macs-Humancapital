"""Recruitment hire: a candidate with no surname cannot be turned into an employee. The hire form (opened from the
candidate) refuses the blank surname, and the candidate stays open, not linked to anyone."""

import pytest
from accounts.models import User
from django.contrib.auth.models import Group
from django.forms import Field

pytestmark = pytest.mark.django_db

SURNAME_REQUIRED = str(Field.default_error_messages["required"])


@pytest.fixture
def hr(hr_user: User) -> User:
    hr_user.groups.add(Group.objects.get(name="HR"))  # the hire form needs the employee right too
    return hr_user


