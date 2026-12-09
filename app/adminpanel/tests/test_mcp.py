"""The MCP token issue service (adminpanel.mcp): the raw token is answered once, the stored row keeps only its hash, the
audit row never carries the raw token, and only the superuser reaches it. Revoke is run_action (adminpanel.review)."""

import hashlib

import pytest
from accounts.models import User
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.http import Http404
from hr_mcp.models import McpToken

from adminpanel.mcp import issue_mcp_token, load_token_form
from adminpanel.models import ADDITION, AdminAction
from adminpanel.review import review_list, run_action

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105


def _user(name: str, superuser: bool = False, perms: tuple[str, ...] = ()) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=True)
    for dotted in perms:
        app_label, codename = dotted.split(".")
        user.user_permissions.add(Permission.objects.get(codename=codename, content_type__app_label=app_label))
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def superuser() -> User:
    return _user("mcp_svc_super", superuser=True)


@pytest.fixture
def owner() -> User:
    return _user("mcp_svc_owner")


def test_issue_returns_raw_token_once(superuser: User, owner: User) -> None:
    out = issue_mcp_token(superuser, owner.pk, "Claude Desktop")
    assert out["ok"] is True
    raw = out["token"]
    assert raw is not None and raw.startswith("mhc_")
    row = McpToken.objects.get(pk=out["id"])
    assert row.prefix == out["prefix"] == raw[:8]
    assert row.token_hash == hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert raw not in (row.token_hash, row.prefix, row.name)
    listed = repr(review_list(superuser, "mcp-tokens"))
    assert raw not in listed
    assert row.token_hash not in listed


def test_issue_for_inactive_user_refused(superuser: User, owner: User) -> None:
    owner.is_active = False
    owner.save(update_fields=["is_active"])
    out = issue_mcp_token(superuser, owner.pk, "Claude Desktop")
    assert out["ok"] is False
    assert out["token"] is None
    assert "user" in out["field_errors"]
    assert not McpToken.objects.exists()


def test_issue_empty_name_refused(superuser: User, owner: User) -> None:
    out = issue_mcp_token(superuser, owner.pk, "")
    assert out["ok"] is False
    assert out["token"] is None
    assert "name" in out["field_errors"]
    assert not McpToken.objects.exists()


def test_logentry_has_no_raw_token(superuser: User, owner: User) -> None:
    out = issue_mcp_token(superuser, owner.pk, "Claude Desktop")
    raw = out["token"]
    assert raw is not None
    entries = AdminAction.objects.filter(
        content_type=ContentType.objects.get_for_model(McpToken), object_id=str(out["id"])
    )
    assert entries.count() == 1
    entry = entries.get()
    assert entry.action_flag == ADDITION
    # object_repr is str(token): the name and the short prefix, as Django's log_actions stored any object.
    assert entry.object_repr == str(McpToken.objects.get(pk=out["id"]))
    assert raw not in entry.object_repr
    assert raw not in entry.change_message


def test_non_superuser_404(owner: User) -> None:
    staff = _user("mcp_svc_staff", perms=("hr_mcp.add_mcptoken",))
    with pytest.raises(Http404):
        issue_mcp_token(staff, owner.pk, "Claude Desktop")
    with pytest.raises(Http404):
        load_token_form(staff)
    assert not McpToken.objects.exists()


def test_form_lists_active_users_only(superuser: User, owner: User) -> None:
    inactive = _user("mcp_svc_inactive")
    User.objects.filter(pk=inactive.pk).update(is_active=False)
    out = load_token_form(superuser)
    values = [choice["value"] for choice in out["users"]]
    assert str(owner.pk) in values
    assert str(inactive.pk) not in values
    assert out["can_add"] is True


def test_revoke_sets_revoked_at_once(superuser: User, owner: User) -> None:
    out = issue_mcp_token(superuser, owner.pk, "Claude Desktop")
    token_id = out["id"]
    assert token_id is not None
    first = run_action(superuser, "mcp-tokens", "revoke", [token_id])
    assert first["done"] == 1
    revoked_at = McpToken.objects.get(pk=token_id).revoked_at
    assert revoked_at is not None
    second = run_action(superuser, "mcp-tokens", "revoke", [token_id])
    assert second["done"] == 0
    assert McpToken.objects.get(pk=token_id).revoked_at == revoked_at
