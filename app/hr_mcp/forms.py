from typing import Any, cast

from accounts.models import User
from django import forms
from employees.forms import StyledModelForm

from hr_mcp.models import McpToken


class McpTokenAddForm(StyledModelForm):
    class Meta:
        model = McpToken
        fields = ("user", "name")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if "user" in self.fields:  # the read-only change page has no form fields
            user_field = cast("forms.ModelChoiceField[Any]", self.fields["user"])
            user_field.queryset = User.objects.filter(is_active=True).order_by("username")
