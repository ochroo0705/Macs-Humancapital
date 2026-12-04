"""The admin panel's home: one tile per model the user may see (counts for the covered models, the registry specs and
the bespoke screens; the rest link to Django admin), and the user's own recent admin actions grouped by local day.
Request-free: takes a User, never an HttpRequest. Rights come from adminpanel.rights (the model's ModelAdmin)."""

from typing import Literal, TypedDict

from accounts.models import User
from django.apps import apps
from django.contrib import admin
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db.models import Model
from django.urls import reverse
from django.utils import timezone
from django.utils.text import capfirst

from adminpanel.registry import APP_NAME_GROUP, BESPOKE, REVIEW, SPECS, AdminSpec, BespokeSpec, ReviewSpec, group_rank
from adminpanel.rights import can

# Content types whose admin actions are noise on the home page (app_label, model_name).
NOISE = {("assistant", "assistantsettings")}
# The bespoke reference lists (departments, positions): one React list screen, no row screen, so a recent action on one
# of their rows opens the list.
LIST_ONLY = frozenset({"departments", "positions"})
RECENT_LIMIT = 30
# A covered model: a registry spec (generic form), a review list or a bespoke spec (its own React screen). All carry
# slug and model.
Covered = AdminSpec | BespokeSpec | ReviewSpec
ACTION_NAMES: dict[int, Literal["add", "change", "delete"]] = {ADDITION: "add", CHANGE: "change", DELETION: "delete"}


class HomeTile(TypedDict):
    label: str
    count: int | None
    url: str
    external: bool


class HomeGroup(TypedDict):
    label: str
    tiles: list[HomeTile]


class RecentItem(TypedDict):
    time: str
    text: str
    action: Literal["add", "change", "delete"]
    url: str | None


class RecentDay(TypedDict):
    day: str
    items: list[RecentItem]


class HomeOut(TypedDict):
    groups: list[HomeGroup]
    recent: list[RecentDay]


def home_page(user: User) -> HomeOut:
    """The home for `user`: the tile groups and the user's own recent admin actions."""
    return HomeOut(groups=_groups(user), recent=_recent(user))


def _groups(user: User) -> list[HomeGroup]:
    grouped: dict[str, list[HomeTile]] = {}
    covered: set[type[Model]] = set()
    for spec in _covered_specs().values():
        covered.add(spec.model)
        if not can(user, spec.model, "view"):
            continue
        grouped.setdefault(spec.group, []).append(_covered_tile(spec))
    for model in admin.site._registry:
        if model in covered or not can(user, model, "module"):
            continue
        meta = model._meta
        url = reverse(f"admin:{meta.app_label}_{meta.model_name}_changelist")
        app_name = str(apps.get_app_config(meta.app_label).verbose_name)
        group_label = APP_NAME_GROUP.get(app_name, app_name)
        tile = HomeTile(label=capfirst(str(meta.verbose_name_plural)), count=None, url=url, external=True)
        grouped.setdefault(group_label, []).append(tile)
    return [
        HomeGroup(label=label, tiles=sorted(tiles, key=lambda tile: tile["label"]))
        for label, tiles in sorted(grouped.items(), key=lambda item: group_rank(item[0]))
    ]


def _covered_specs() -> dict[str, Covered]:
    """Every covered screen by slug: the registry specs, the review lists and the bespoke screens. help-examples is both
    a review list and a bespoke screen under one slug and one model; the bespoke one is listed (it is the screen the
    tile opens), so the tile appears once."""
    return {spec.slug: spec for spec in [*SPECS.values(), *REVIEW.values(), *BESPOKE.values()]}


def _covered_tile(spec: Covered) -> HomeTile:
    # A one-row screen (a settings page) has nothing to count.
    singleton = bool(getattr(spec, "singleton", False))
    return HomeTile(
        label=spec.label,
        count=None if singleton else spec.model.objects.count(),
        url=f"/admin-app/{spec.slug}/",
        external=False,
    )


def _recent(user: User) -> list[RecentDay]:
    """The user's own actions on models the user may view, newest first, capped at RECENT_LIMIT after that filter."""
    viewable = [model for model in admin.site._registry if can(user, model, "view")]
    type_ids = [ContentType.objects.get_for_model(model).pk for model in viewable]
    entries = LogEntry.objects.filter(user_id=user.pk, content_type_id__in=type_ids).select_related("content_type")
    for app_label, model_name in NOISE:
        entries = entries.exclude(content_type__app_label=app_label, content_type__model=model_name)
    rows = list(entries.order_by("-action_time", "-pk")[:RECENT_LIMIT])
    existing = _existing_urls(rows)

    days: dict[str, list[RecentItem]] = {}
    for entry in rows:
        local = timezone.localtime(entry.action_time)
        model = entry.content_type.model_class()
        kind = capfirst(str(model._meta.verbose_name)) if model is not None else entry.content_type.model
        days.setdefault(local.date().isoformat(), []).append(
            RecentItem(
                time=local.isoformat(),
                text=f"{kind}: {entry.object_repr}",
                action=ACTION_NAMES[entry.action_flag],
                url=existing.get((entry.content_type_id, entry.object_id)),
            )
        )
    return [RecentDay(day=day, items=days[day]) for day in sorted(days, reverse=True)]


def _existing_urls(rows: list[LogEntry]) -> dict[tuple[int, str], str]:
    """The covered screen for each (content type id, object id) in `rows` whose object still exists. The rows are
    already limited to models the user may view. One query per covered model, no query per row."""
    spec_by_model: dict[type[Model], Covered] = {spec.model: spec for spec in [*SPECS.values(), *BESPOKE.values()]}
    candidates: list[tuple[int, str, Covered, int]] = []
    wanted: dict[Covered, set[int]] = {}
    for entry in rows:
        spec = spec_by_model.get(entry.content_type.model_class())
        if spec is None:
            continue
        try:
            pk = int(entry.object_id)
        except (TypeError, ValueError):
            continue
        candidates.append((entry.content_type_id, entry.object_id, spec, pk))
        wanted.setdefault(spec, set()).add(pk)
    alive: dict[Covered, set[int]] = {
        spec: set(spec.model.objects.filter(pk__in=pks).values_list("pk", flat=True)) for spec, pks in wanted.items()
    }
    return {(ct_id, object_id): _screen_url(spec, pk) for ct_id, object_id, spec, pk in candidates if pk in alive[spec]}


def _screen_url(spec: Covered, pk: int) -> str:
    """The React screen of one row: a singleton has one screen with no pk, a list-only screen (the reference lists) has
    no row screen, and every other model has one per row."""
    if isinstance(spec, BespokeSpec) and (spec.singleton or spec.slug in LIST_ONLY):
        return f"/admin-app/{spec.slug}/"
    return f"/admin-app/{spec.slug}/{pk}/"
