"""GET /api/v1/me/saved: the viewer's own saved things, the saved tables and the saved report views, in one list.

- The tables come from assistant.saved_tables.own_tables, and only when the workspace gate is open for the viewer; a
  closed gate leaves them out (not an error), and the views still list.
- The views come from reports.services.saved_views.own_views, which already skips the reports the viewer cannot open.
- `kind` ("table", "view"), `visibility` ("shared", "private") and `q` (the name only, case-insensitive) narrow the
  list. Anything else in `kind` or `visibility` means all, and is echoed as "". Rows are sorted newest change first.

Read-only. The viewer is the author of every row, so can_delete is always true.
"""

from datetime import datetime

from assistant import ws_gate
from assistant.models import SavedTable
from assistant.saved_tables import VISIBILITIES, own_tables
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from ninja import Router, Schema
from ninja.security import django_auth
from reports.services.saved_views import own_views

from api.popups import request_user

my_saved_router = Router(tags=["me"])

KINDS = ("table", "view")
VISIBILITY_LABELS = dict(SavedTable._meta.get_field("visibility").choices)  # the model's own labels, by value


class MySavedRowOut(Schema):
    kind: str  # "table" or "view"
    id: int
    name: str
    report_key: str  # the report of a view; "" for a table
    report_title: str  # the report's title for a view; "" for a table
    visibility: str  # "shared" or "private"
    visibility_label: str
    updated: datetime
    updated_on: str  # the date of updated in the site's time zone, YYYY-MM-DD
    open_url: str  # a table: /assistant/saved/{id}/; a view: the report address that opens it for the viewer
    can_delete: bool  # always True: the viewer is the author


class MySavedListOut(Schema):
    rows: list[MySavedRowOut]
    q: str  # the search as applied (trimmed, NUL characters dropped)
    kind: str  # "table", "view" or "" (all)
    visibility: str  # "shared", "private" or "" (all)


def _search(raw: str) -> str:
    """The search as applied: NUL characters dropped, surrounding white space trimmed."""
    return raw.replace("\x00", "").strip()


def _rows(user: object, q: str, kind: str, visibility: str) -> list[MySavedRowOut]:
    """Every row the viewer may see under the filters, newest change first."""
    rows: list[MySavedRowOut] = []
    needle = q.casefold()
    if kind in ("", "table") and ws_gate.can_use_workspace(user):  # type: ignore[arg-type]
        for table in own_tables(user):  # type: ignore[arg-type]
            rows.append(
                MySavedRowOut(
                    kind="table",
                    id=table.pk,
                    name=table.name,
                    report_key="",
                    report_title="",
                    visibility=table.visibility,
                    visibility_label=VISIBILITY_LABELS.get(table.visibility, ""),
                    updated=table.updated_at,
                    updated_on=timezone.localtime(table.updated_at).date().isoformat(),
                    open_url=f"/assistant/saved/{table.pk}/",
                    can_delete=True,
                )
            )
    if kind in ("", "view"):
        for view in own_views(user):  # type: ignore[arg-type]
            rows.append(
                MySavedRowOut(
                    kind="view",
                    id=view.id,
                    name=view.name,
                    report_key=view.report_key,
                    report_title=view.report_title,
                    visibility=view.visibility,
                    visibility_label=VISIBILITY_LABELS.get(view.visibility, ""),
                    updated=view.updated,
                    updated_on=timezone.localtime(view.updated).date().isoformat(),
                    open_url=view.open_url,
                    can_delete=True,
                )
            )
    kept = [
        row
        for row in rows
        if (not visibility or row.visibility == visibility) and (not needle or needle in row.name.casefold())
    ]
    kept.sort(key=lambda row: row.updated, reverse=True)
    return kept


@my_saved_router.get("", response={200: MySavedListOut}, auth=django_auth)
def my_saved_list(
    request: HttpRequest, response: HttpResponse, q: str = "", kind: str = "", visibility: str = ""
) -> MySavedListOut:
    user = request_user(request)
    q = _search(q)
    kind = kind if kind in KINDS else ""
    visibility = visibility if visibility in VISIBILITIES else ""
    response["Cache-Control"] = "no-store"
    return MySavedListOut(
        rows=_rows(user, q, kind, visibility),
        q=q,
        kind=kind,
        visibility=visibility,
    )
