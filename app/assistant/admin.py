from collections.abc import Sequence
from typing import Any

from django.conf import settings
from django.contrib import admin, messages
from django.db.models import Exists, OuterRef, QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.urls import path, reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin

from . import learning, review
from .catalog import PROVIDER_CHOICES
from .check import check_connection
from .entries import ENTRY_BY_KEY
from .forms import AssistantSettingsForm, HelpExampleForm
from .models import AssistantSettings, HelpExample, HelpQuestion, SavedTable, VerifiedQuery


@admin.register(HelpQuestion)
class HelpQuestionAdmin(ModelAdmin):  # type: ignore[misc]
    """The question log is read-only: rows are written by the assistant service only."""

    list_display = (
        "asked_at",
        "user",
        "question",
        "outcome",
        "error",
        "entry",
        "tool",
        "not_applied_short",
        "corrected",
        "duration_ms",
        "tokens_in",
        "tokens_out",
        "sql_rows",
        "salary_flag",
    )
    list_filter = ("outcome", "tool", "entry", "asked_at", "user")
    search_fields = ("question", "query")
    list_select_related = ("user",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def get_queryset(self, request: HttpRequest) -> QuerySet[HelpQuestion]:
        """Annotates whether an active correction uses the row as its source (one query for the whole page)."""
        queryset: QuerySet[HelpQuestion] = super().get_queryset(request)
        return queryset.annotate(corrected=Exists(HelpExample.objects.filter(source=OuterRef("pk"), active=True)))

    @admin.display(boolean=True, description="Засварласан")
    def corrected(self, obj: HelpQuestion) -> bool:
        return bool(getattr(obj, "corrected", False))  # set by get_queryset

    @admin.display(description="Хэрэглээгүй хэсэг")
    def not_applied_short(self, obj: HelpQuestion) -> str:
        """The parts the answer could not use, cut for the list (see `review.short_text`)."""
        return review.short_text(obj.not_applied)

    def get_list_display(self, request: HttpRequest) -> Sequence[Any]:
        """Adds the name warning after the question, and the «Засах» link when the user may add corrections.
        The employee names are loaded once per changelist request, not once per row."""
        names = learning.employee_names()

        @admin.display(description="Анхааруулга")
        def name_flag(obj: HelpQuestion) -> str:
            return review.NAME_FLAG_TEXT if learning.name_hits(obj.question, names) else ""

        columns = list(super().get_list_display(request))
        columns.insert(columns.index("question") + 1, name_flag)
        if request.user.has_perm("assistant.add_helpexample"):

            @admin.display(description="Засвар")
            def fix_link(obj: HelpQuestion) -> str:
                url = reverse("admin:assistant_helpexample_add") + f"?source={obj.pk}"
                return format_html('<a href="{}">Засах</a>', url)

            columns.append(fix_link)
        return columns


# The rules live in `assistant.review`; the old private names stay here as aliases (existing tests import them).
_name_message = review.name_warning_text
_names_a_person = review.names_a_person
_approval_check = review.approval_check


@admin.register(HelpExample)
class HelpExampleAdmin(ModelAdmin):  # type: ignore[misc]
    """Corrections: what a question should be answered with. Rows are never deleted; switch `active` off instead."""

    form = HelpExampleForm
    list_display = (
        "question",
        "entry_title",
        "kind",
        "active",
        "created_by",
        "created_at",
        "source_link",
    )
    list_filter = ("kind", "active", "entry")
    search_fields = ("question",)
    list_select_related = ("created_by", "source")
    actions = ("activate", "deactivate", "export_json")
    # `source` itself is the hidden form field (see HelpExampleForm); the readable link is `source_link`.
    readonly_fields = (
        "name_warning",
        "asker_entries",
        "source_link",
        "created_by",
        "created_at",
        "changed_at",
    )

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def get_list_display(self, request: HttpRequest) -> Sequence[Any]:
        """Adds the usage column before `created_by`. Its used-ids set is computed once per changelist request."""
        used = learning.used_example_ids()

        @admin.display(description="Хэрэглээ")
        def usage(obj: HelpExample) -> str:
            return learning.usage_label(obj, used)

        columns = list(super().get_list_display(request))
        columns.insert(columns.index("created_by"), usage)
        return columns

    @admin.display(description="Зөв хариулт")
    def entry_title(self, obj: HelpExample) -> str:
        return review.entry_title_text(obj)

    @admin.display(description="Анхааруулга")
    def name_warning(self, obj: HelpExample) -> str:
        hits = learning.name_hits(obj.question)
        return review.name_warning_text(hits) if hits else "—"

    @admin.display(description="Асуусан хүн")
    def asker_entries(self, obj: HelpExample) -> str:
        source = obj.source
        if source is None:
            return "—"
        titles = [ENTRY_BY_KEY[key].title for key in source.allowed.split(",") if key in ENTRY_BY_KEY]
        if not titles:
            return "—"
        return "Асуусан хүнд боломжтой байсан: " + ", ".join(titles)

    @admin.display(description="Эх асуулт")
    def source_link(self, obj: HelpExample) -> str:
        if obj.source_id is None:
            return "—"
        url = reverse("admin:assistant_helpquestion_change", args=[obj.source_id])
        return format_html('<a href="{}">Асуулт #{}</a>', url, obj.source_id)

    def get_changeform_initial_data(self, request: HttpRequest) -> dict[str, Any]:
        """`?source=<pk>` from the log: prefill the question and entry the asker saw, as a new example."""
        raw = request.GET.get("source", "")
        source = HelpQuestion.objects.filter(pk=int(raw)).first() if raw.isdecimal() else None
        if source is None:
            return {}
        return {
            "question": source.question,
            "entry": source.entry,
            "kind": "example",
            "active": True,
            "source": source.pk,
        }

    @admin.action(description="Идэвхжүүлэх", permissions=["change"])
    def activate(self, request: HttpRequest, queryset: QuerySet[HelpExample]) -> None:
        result = review.activate_examples(list(queryset.values_list("pk", flat=True)))
        text = f"{result['done']} идэвхжлээ, {result['skipped']} алгаслаа"
        if result["refused"]:
            messages.warning(request, f"{text}: " + "; ".join(result["refused"]))
        else:
            messages.success(request, text)

    @admin.action(description="Идэвхгүй болгох", permissions=["change"])
    def deactivate(self, request: HttpRequest, queryset: QuerySet[HelpExample]) -> None:
        result = review.deactivate_examples(list(queryset.values_list("pk", flat=True)))
        messages.success(request, f"{result['done']} идэвхгүй болголоо")

    @admin.action(description="Экспортлох", permissions=["view"])
    def export_json(self, request: HttpRequest, queryset: QuerySet[HelpExample]) -> HttpResponse:
        """The active corrections as a JSON file for review (see `review.export_examples`)."""
        name, body = review.export_examples(list(queryset.values_list("pk", flat=True)))
        response = HttpResponse(body, content_type="application/json; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response

    def save_model(self, request: HttpRequest, obj: HelpExample, form: Any, change: bool) -> None:
        if not change and request.user.is_authenticated:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
        hits = learning.name_hits(obj.question)
        if hits:
            messages.warning(request, review.name_warning_text(hits))


@admin.register(VerifiedQuery)
class VerifiedQueryAdmin(ModelAdmin):  # type: ignore[misc]
    """The review queue for answers marked correct. Rows are not edited by hand: approval and rejection are the actions,
    and approval re-checks the SQL (see `_approval_check`). The change page only shows the row."""

    list_display = ("created_at", "question", "status", "views", "proposed_by", "reviewed_by", "reviewed_at")
    list_filter = ("status",)
    search_fields = ("question",)
    list_select_related = ("proposed_by", "reviewed_by")
    actions = ("approve", "reject")
    readonly_fields = (
        "question",
        "sql",
        "views",
        "status",
        "source",
        "proposed_by",
        "reviewed_by",
        "reviewed_at",
        "note",
        "created_at",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def save_model(self, request: HttpRequest, obj: VerifiedQuery, form: Any, change: bool) -> None:
        """Nothing to save: every field is read-only, so the change page cannot set a status by hand."""

    @admin.action(description="Зөвшөөрөх", permissions=["change"])  # needs native read
    def approve(self, request: HttpRequest, queryset: QuerySet[VerifiedQuery]) -> None:
        result = review.approve_rows(request.user, list(queryset.values_list("pk", flat=True)))  # type: ignore[arg-type]
        text = f"{result['done']} зөвшөөрлөө, {result['skipped']} алгаслаа"  # needs native read
        if result["refused"]:
            messages.warning(request, f"{text}: " + "; ".join(result["refused"]))
        else:
            messages.success(request, text)

    @admin.action(description="Татгалзах", permissions=["change"])  # needs native read
    def reject(self, request: HttpRequest, queryset: QuerySet[VerifiedQuery]) -> None:
        result = review.reject_rows(request.user, list(queryset.values_list("pk", flat=True)))  # type: ignore[arg-type]
        messages.success(request, f"{result['done']} татгалзлаа")  # needs native read


@admin.register(SavedTable)
class SavedTableAdmin(ModelAdmin):  # type: ignore[misc]
    """Saved workspace tables, for review. Tables are saved from the workspace and listed under «Тайлан»; the admin
    only lists them and deletes with the usual permission."""

    list_display = ("name", "visibility", "author", "updated_at")
    list_filter = ("visibility",)
    search_fields = ("name",)
    list_select_related = ("author",)
    readonly_fields = ("name", "visibility", "sql", "labels", "settings", "author", "created_at", "updated_at")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False  # the SQL must only come from a checked workspace tab; a change here would skip that check


@admin.register(AssistantSettings)
class AssistantSettingsAdmin(ModelAdmin):  # type: ignore[misc]
    """One settings page, no list. Before the first save the page starts from the .env values (the key included, so
    saving keeps it); nothing is written until Save, so just opening the page never changes how the assistant runs."""

    form = AssistantSettingsForm
    change_form_after_template = "admin/assistant/test_connection.html"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def get_object(
        self, request: HttpRequest, object_id: str, from_field: str | None = None
    ) -> AssistantSettings | None:
        row = AssistantSettings.objects.filter(pk=1).first()
        if row is not None:
            return row
        return AssistantSettings(
            pk=1,
            provider=settings.ASSISTANT_PROVIDER if settings.ASSISTANT_PROVIDER in dict(PROVIDER_CHOICES) else "",
            proxy_url=settings.AI_PROXY_URL,
            api_key=settings.ASSISTANT_API_KEY,
            model=settings.ASSISTANT_MODEL,
            timeout=settings.ASSISTANT_TIMEOUT,
        )

    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        return HttpResponseRedirect(reverse("admin:assistant_assistantsettings_change", args=[1]))

    def get_urls(self) -> list[Any]:
        custom = [
            path("test/", self.admin_site.admin_view(self.test_connection), name="assistant_assistantsettings_test"),
        ]
        return custom + list(super().get_urls())

    def test_connection(self, request: HttpRequest) -> HttpResponse:
        """Tries one tiny call with the values typed in the form (an empty key box means the saved key) and says
        whether it worked. Saves nothing."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_change_permission(request):
            return JsonResponse({"ok": False, "message": "Эрх хүрэлцэхгүй."}, status=403)
        form = AssistantSettingsForm(request.POST, instance=self.get_object(request, "1"))
        if not form.is_valid():
            problems = "; ".join(
                f"{form.fields[name].label}: {' '.join(str(e) for e in errors)}"
                for name, errors in form.errors.items()
                if name in form.fields
            )
            return JsonResponse({"ok": False, "message": problems or "Талбаруудаа шалгана уу."})
        ok, message = check_connection(form.cleaned_data)
        return JsonResponse({"ok": ok, "message": message})
