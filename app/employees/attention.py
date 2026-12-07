"""The "needs attention" strip above the employee list."""

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property

from accounts.models import User
from config import paths
from django.db.models import Q
from django.utils import timezone
from lists.models import DEATH, MeaningfulEntry
from macs.models import ContactRow

from employees import access
from employees.listing import Row
from employees.models import (
    AttentionDismissal,
    Employee,
    Event,
    EventQuerySet,
    EventType,
    ProfileChangeRequest,
    ext_of,
)
from employees.services import events, setup

PROBATION_DAYS = 14
CONTRACT_DAYS = 30
SCHEDULED_DAYS = 14


OVERDUE, DUE, MISSING = 0, 1, 2  # urgency: shown in this order, dated ones by date


# Where a missing-data item is fixed: the salary tab holds the bank, the personal tab's first group the contacts.
# A pending profile change is decided on the personal tab.
ANCHORS = {"bank": "#salary", "emergency": "#personal-basic", "profile_request": "#personal"}


@dataclass
class Attention:
    employee: Employee | None
    text: str
    kind: str
    urgency: int = MISSING
    due: date | None = None
    url: str = ""  # where a system item links to; employee is None for those
    ref: str = ""  # tells apart items of one kind and employee with the same text (a request's pk); "" for the rest

    @property
    def anchor(self) -> str:
        """The employee-page tab (#hash) where this item is fixed; "" opens the default tab."""
        return ANCHORS.get(self.kind, "")

    @property
    def key(self) -> str:
        """Identity for "Мэдлээ": the text carries the date and the overdue wording."""
        pk = self.employee.pk if self.employee else 0
        middle = f":{self.ref}" if self.ref else ""
        return f"{self.kind}:{pk}{middle}:{self.text}"[:300]


def _fmt(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def sees_hr_dates(user: User) -> bool:
    """Whether this user sees the dated items (contract, probation, return, scheduled, waiting).

    Needs the manage, salary or leave right; the leave right counts only once annual leave is configured.
    """
    from leave import access as leave_access  # local import: leave depends on employees, not the reverse
    from leave.services import ledger as leave_ledger

    can_leave = leave_access.can_view(user) and leave_ledger.annual_configured()
    return access.can_manage(user) or access.can_view_salary(user) or can_leave


def probation_end(row: Row) -> date | None:
    ext = ext_of(row.employee)
    return ext.probation_end if ext is not None else None


def contract_end(row: Row) -> date | None:
    return row.job.contract_end if row.job else None


def planned_return(row: Row, today: date) -> date | None:
    """Planned return of a row on long leave today; None for any other row."""
    if row.state != "long_leave":
        return None
    return events.leave_until(row.employee, today)


def dated_events(
    employee_ids: Iterable[int], can_salary: bool, *, start: date | None = None, waiting: bool = False
) -> EventQuerySet:
    """Not cancelled events of these employees. Applied ones on or after `start` (None: no lower bound);
    `waiting=True` gives the changes still waiting for their signed order, and ignores `start`.
    Salary changes only with the salary right."""
    qs = Event.objects.filter(employee_id__in=list(employee_ids), cancelled_at__isnull=True)
    if waiting:
        qs = qs.filter(applied_at__isnull=True)
    else:
        qs = qs.applied()
        if start is not None:
            qs = qs.filter(effective__gte=start)
    if not can_salary:
        qs = qs.exclude(type=EventType.SALARY_CHANGE)
    return qs


def _scheduled(rows: list[Row], today: date, can_salary: bool) -> list[Attention]:
    """Future-dated, not cancelled events: any termination, others within SCHEDULED_DAYS."""
    if not rows:
        return []
    by_pk = {r.employee.pk: r.employee for r in rows}
    horizon = today + timedelta(days=SCHEDULED_DAYS)
    upcoming = dated_events(list(by_pk), can_salary, start=today + timedelta(days=1)).filter(
        Q(type=EventType.TERMINATION) | Q(effective__lte=horizon)
    )
    out: list[Attention] = []
    for ev in upcoming:
        e = by_pk[ev.employee_id]
        if ev.type == EventType.TERMINATION:
            out.append(Attention(e, f"Гарах: {_fmt(ev.effective)}", "termination", DUE, ev.effective))
        else:
            out.append(
                Attention(
                    e, f"Төлөвлөсөн: {ev.get_type_display()} {_fmt(ev.effective)}", "scheduled", DUE, ev.effective
                )
            )
    return out


def _awaiting(rows: list[Row], today: date, can_salary: bool) -> list[Attention]:
    """Changes waiting for their signed order: one line each, overdue once their date has come."""
    if not rows:
        return []
    by_pk = {r.employee.pk: r.employee for r in rows}
    waiting = dated_events(list(by_pk), can_salary, waiting=True)
    out: list[Attention] = []
    for ev in waiting:
        due = ev.effective <= today
        text = f"{ev.get_type_display()} {_fmt(ev.effective)} — гарын үсэг хүлээж байна"
        if due:
            text += ", хугацаа нь болсон"
        out.append(Attention(by_pk[ev.employee_id], text, "awaiting", OVERDUE if due else DUE, ev.effective))
    return out


def _death_meaning_missing(user: User) -> list[Attention]:
    """QC 3c: "died" is only recorded once the Lists meaning for death is set; list managers are told."""
    if not user.has_perm("lists.manage_lists") or MeaningfulEntry.get(DEATH) is not None:
        return []
    return [
        Attention(
            None,
            "Жагсаалт: «Нас барсан» шалтгаан тохируулаагүй",
            "lists_death",
            MISSING,
            url=paths.lists_meaning(),
        )
    ]


def _leave_not_configured(user: User) -> list[Attention]:
    """Leave is visible but no annual leave type is chosen yet: whoever can change the settings is told."""
    from leave import access as leave_access  # local import: leave depends on employees, not the reverse
    from leave.services import ledger as leave_ledger

    if not (leave_access.can_view(user) and leave_access.can_manage_settings(user)):
        return []
    if leave_ledger.annual_configured():
        return []
    return [
        Attention(
            None,
            "Ээлжийн амралтын төрлийг сонгоогүй байна",
            "leave_not_configured",
            MISSING,
            url=paths.leave_settings(),
        )
    ]


def _approval_role_removed(user: User) -> list[Attention]:
    """A role used for leave approval was deleted, so the approval setting changed: whoever can change it is told."""
    from leave import access as leave_access  # local import: leave depends on employees, not the reverse
    from leave.models import LeaveSettings

    if not leave_access.can_manage_settings(user):
        return []
    if not LeaveSettings.objects.filter(pk=1, approval_role_removed=True).exists():
        return []
    return [
        Attention(
            None,
            "Чөлөө батлах роль устгагдсан тул тохиргоо өөрчлөгдсөн",
            "leave_approval_role_removed",
            MISSING,
            url=paths.leave_settings(),
        )
    ]


def _leave_requests_waiting(user: User, today: date) -> list[Attention]:
    """Approvers are told how many leave requests wait for them, with a link to the requests list (spec 5.5)."""
    from leave.services import approvers as leave_approvers  # local import: leave depends on employees

    if not leave_approvers.requests_active(user):  # approval on, or requests still waiting (spec 5.1)
        return []
    if not leave_approvers.may_decide(user, today):  # cheap pre-check before the queue is worked out
        return []
    count = len(leave_approvers.waiting_for_cached(user, today))
    if count == 0:
        return []
    return [
        Attention(
            None,
            f"{count} чөлөөний хүсэлт таныг хүлээж байна",
            "leave_requests",
            DUE,
            url=paths.leave_requests(),
        )
    ]


def _tasks_waiting(user: User, today: date) -> list[Attention]:
    """Users who own open checklist tasks (either kind) are told how many wait for them, linking to their task list."""
    from checklists.services import owners  # local import: checklists depends on employees, not the reverse

    if not owners.may_have_tasks(user, today):  # cheap pre-check before the tasks are worked out
        return []
    count = len(owners.my_tasks(user, today))
    if count == 0:
        return []
    return [
        Attention(
            None,
            f"{count} даалгавар таныг хүлээж байна",
            "checklist_tasks",
            DUE,
            url=paths.checklists_mine(),
        )
    ]


def _profile_requests(user: User) -> list[Attention]:
    """HR (manage right) sees each open profile-change request of an employee in their scope, one line each."""
    if not access.can_manage(user):
        return []
    requests = ProfileChangeRequest.objects.filter(
        status=ProfileChangeRequest.Status.PENDING, employee__in=access.visible_employees(user)
    ).select_related("employee")
    return [
        Attention(
            req.employee,
            "хувийн мэдээллийн өөрчлөлтийн хүсэлт",
            "profile_request",
            DUE,
            timezone.localtime(req.created_at).date(),
            ref=str(req.pk),
        )
        for req in requests
    ]


def items(user: User, rows: list[Row], today: date) -> list[Attention]:
    can_manage = access.can_manage(user)
    can_salary = access.can_view_salary(user)
    system_items = (
        _death_meaning_missing(user)
        + _leave_not_configured(user)
        + _approval_role_removed(user)
        + _leave_requests_waiting(user, today)
        + _tasks_waiting(user, today)
        + _profile_requests(user)
    )
    from leave import access as leave_access  # local import: leave depends on employees, not the reverse
    from leave.services import entitlement as leave_entitlement
    from leave.services import ledger as leave_ledger
    from leave.services.fmt import fmt_days
    from leave.services.rows import LeaveRow

    can_leave = leave_access.can_view(user) and leave_ledger.annual_configured()
    # Waiting changes use every visible employee, left ones too: a waiting rehire belongs to a left employee.
    awaiting = _awaiting(rows, today, can_salary)
    if not sees_hr_dates(user):
        return _sorted(awaiting + system_items)
    rows = [r for r in rows if r.state != "left"]
    # Emergency contacts are production rows (contacting); an employee with none is listed.
    with_contact = set(
        ContactRow.objects.filter(employee_id__in=[r.employee.pk for r in rows]).values_list("employee_id", flat=True)
    )
    with_account: set[int] = set()
    if can_salary:
        with_account = set(  # the bank account is a production column (Employee.account_no)
            Employee.objects.filter(pk__in=[r.employee.pk for r in rows])
            .exclude(account_no__isnull=True)
            .exclude(account_no="")
            .values_list("pk", flat=True)
        )
    # Leave balance and setup state for everyone at once (a lookup per person made this page slow at 300 staff).
    started: set[int] = set()
    balances: dict[int, tuple[list[leave_ledger.Period], list[LeaveRow]]] = {}
    if can_leave:
        starts = leave_entitlement.employment_starts(r.employee for r in rows)
        started = {pk for pk, day in starts.items() if day is not None and day <= today}
        # Read-only: periods never writes grants, so a list GET stays free of side effects.
        balances = leave_ledger.periods_many((r.employee for r in rows if r.employee.pk in started), today)
    setup_done: dict[int, bool] = {}
    if can_manage:
        setup_done = setup.complete_many(
            (r.employee for r in rows if (x := ext_of(r.employee)) is not None and x.setup_required), user
        )
    out: list[Attention] = []
    for r in rows:
        e = r.employee
        ext = ext_of(e)
        pe = probation_end(r)
        emptype = r.job.emptype if r.job else None
        if can_manage and emptype == 9 and pe is not None and pe < today:
            out.append(
                Attention(
                    e,
                    f"Туршилтын хугацаа {_fmt(pe)}-нд дууссан — төрөл өөрчлөх тушаал гаргана уу",
                    "probation_ended",
                    OVERDUE,
                    pe,
                )
            )
        if pe is not None and today <= pe <= today + timedelta(days=PROBATION_DAYS):
            out.append(Attention(e, f"Туршилтын хугацаа {_fmt(pe)}-нд дуусна", "probation", DUE, pe))
        ce = contract_end(r)
        if ce is not None:
            if today <= ce <= today + timedelta(days=CONTRACT_DAYS):
                out.append(Attention(e, f"Гэрээ {_fmt(ce)}-нд дуусна", "contract", DUE, ce))
            elif ce < today and emptype == 5 and can_manage:
                out.append(
                    Attention(
                        e,
                        f"Гэрээ {_fmt(ce)}-нд дууссан — төрөл өөрчлөх тушаал гаргана уу",
                        "contract_ended",
                        OVERDUE,
                        ce,
                    )
                )
            elif ce < today and r.state == "active":
                out.append(Attention(e, f"Гэрээ {_fmt(ce)}-нд дууссан", "contract", OVERDUE, ce))
        back = planned_return(r, today)
        if back is not None and back < today:
            out.append(Attention(e, f"Чөлөөнөөс буцах огноо өнгөрсөн: {_fmt(back)}", "leave", OVERDUE, back))
        elif back is not None and back <= today + timedelta(days=SCHEDULED_DAYS):
            out.append(Attention(e, f"Чөлөөнөөс буцах: {_fmt(back)}", "leave", DUE, back))
        if can_leave and e.pk in started:
            found, _ = balances[e.pk]
            current = next((p for p in found if p.start <= today <= p.end), None)
            if current is not None and current.left < 0:
                out.append(
                    Attention(
                        e, f"Ээлжийн амралтын үлдэгдэл хасах: {fmt_days(current.left)} хоног", "leave_balance", OVERDUE
                    )
                )
            if any(p.doubled for p in found):
                out.append(Attention(e, "Ээлжийн амралт: давхардсан эрх", "leave_doubled", DUE))
        if can_manage and ext is not None and ext.setup_required and not setup_done[e.pk]:
            out.append(Attention(e, "Бүрдүүлэлт дутуу", "setup"))
        if access.can_view_personal(user, e) and e.pk not in with_contact:
            out.append(Attention(e, "Яаралтай үед холбогдох хүн бүртгээгүй", "emergency"))
        if can_salary and e.pk not in with_account:
            out.append(Attention(e, "Банкны мэдээлэл бүртгээгүй", "bank"))
    out.extend(_scheduled(rows, today, can_salary))
    out.extend(awaiting)
    out.extend(system_items)
    return _sorted(out)


def _sorted(out: list[Attention]) -> list[Attention]:
    """Most urgent first: overdue, then due soonest, then missing data; ties by name."""
    out.sort(
        key=lambda a: (
            a.urgency,
            a.due or date.max,
            a.employee.full_name if a.employee else "",
            a.employee.pk if a.employee else 0,
        )
    )
    return out


# An open group shows this many items; the rest load on demand behind «Бүгдийг харах (N) →»
# (a box with every item was 770 KB at 300 staff).
GROUP_LIMIT = 3

# A whole missing-data group (a gap row) loads this many people per request; the rest sit behind «+ N бусад →».
GAP_PAGE = 8

# Group headings per (kind, urgency); a kind not listed falls back to its first item's text.
GROUP_LABELS: dict[tuple[str, int], str] = {
    ("termination", DUE): "Ажлаас гарах",
    ("scheduled", DUE): "Төлөвлөсөн өөрчлөлт",
    ("awaiting", DUE): "Гарын үсэг хүлээж буй өөрчлөлт",
    ("awaiting", OVERDUE): "Гарын үсэг хүлээж буй өөрчлөлт — хугацаа нь болсон",
    ("probation", DUE): "Туршилтын хугацаа дуусах",
    ("contract", DUE): "Гэрээ дуусах",
    ("contract", OVERDUE): "Гэрээ дууссан",
    ("probation_ended", OVERDUE): "Туршилтын хугацаа дууссан",
    ("contract_ended", OVERDUE): "Гэрээ дууссан (төрөл өөрчлөх)",
    ("leave", DUE): "Чөлөөнөөс буцах",
    ("leave", OVERDUE): "Чөлөөнөөс буцах огноо өнгөрсөн",
    ("leave_balance", OVERDUE): "Ээлжийн амралтын үлдэгдэл хасах",
    ("leave_doubled", DUE): "Ээлжийн амралт: давхардсан эрх",
    ("setup", MISSING): "Бүрдүүлэлт дутуу",
    ("emergency", MISSING): "Яаралтай үед холбогдох хүн дутуу",
    ("bank", MISSING): "Банкны мэдээлэл дутуу",
    ("lists_death", MISSING): "Жагсаалтын утга дутуу",
    ("leave_requests", DUE): "Чөлөөний хүсэлт батлах",
    ("checklist_tasks", DUE): "Даалгавар таныг хүлээж байна",
    ("profile_request", DUE): "Хувийн мэдээллийн өөрчлөлтийн хүсэлт",
}


# Where a group's «Бүгдийг нээх →» link leads: kind -> (url name, query). A kind not listed has no page.
GROUP_URLS: dict[str, tuple[str, dict[str, str]]] = {
    "leave_requests": ("leave:requests", {}),
    "checklist_tasks": ("checklists:mine", {}),
}  # "awaiting" has no entry: OrderState has no value for "waiting for a signed order"
GROUP_PAGES: dict[str, Callable[[], str]] = {
    "leave:requests": paths.leave_requests,
    "checklists:mine": paths.checklists_mine,
}  # the address of each GROUP_URLS name


def label_clashes(items: list[Attention]) -> set[int]:
    """Employee pks whose short name («Б. Азжаргал») another person in `items` shares: their chips show the code too."""
    names = {a.employee.pk: a.employee.short_name for a in items if a.employee is not None}
    counts = Counter(names.values())
    return {pk for pk, name in names.items() if counts[name] > 1}


@dataclass
class Group:
    kind: str
    urgency: int
    label: str
    items: list[Attention]

    @cached_property
    def clashes(self) -> set[int]:
        """Employee pks in this group whose chips need the code (see `label_clashes`)."""
        return label_clashes(self.items)

    @property
    def url(self) -> str:
        """The page that lists this group in full; "" when the kind has no natural page."""
        if self.kind not in GROUP_URLS:
            return ""
        name, query = GROUP_URLS[self.kind]
        return paths.with_query(GROUP_PAGES[name](), query)

    @property
    def dated(self) -> bool:
        """Dated items (and those with their own detail text) show one line each; the rest show as name chips."""
        return any(a.due is not None for a in self.items) or self.kind == "leave_balance"

    @property
    def shown(self) -> list[Attention]:
        return self.items[:GROUP_LIMIT]

    @property
    def nearest(self) -> date | None:
        """The earliest date among the group's items (None for groups without dates), for the closed line."""
        return min((a.due for a in self.items if a.due is not None), default=None)

    @property
    def more(self) -> int:
        """How many items sit behind the «Бүгдийг харах» button."""
        return max(0, len(self.items) - GROUP_LIMIT)


def group(found: list[Attention]) -> list[Group]:
    """Items grouped by problem, in the order of their most urgent item (`found` is already sorted)."""
    groups: dict[tuple[str, int], Group] = {}
    for a in found:
        key = (a.kind, a.urgency)
        if key not in groups:
            groups[key] = Group(a.kind, a.urgency, GROUP_LABELS.get(key, a.text), [])
        groups[key].items.append(a)
    return sorted(groups.values(), key=lambda g: g.urgency)


@dataclass
class Tiers:
    """The groups sorted into three tiers: overdue, due soon, and missing data."""

    urgent: list[Group]
    soon: list[Group]
    gaps: list[Group]

    @property
    def urgent_count(self) -> int:
        return sum(len(g.items) for g in self.urgent)

    @property
    def soon_count(self) -> int:
        return sum(len(g.items) for g in self.soon)

    @property
    def gap_count(self) -> int:
        return sum(len(g.items) for g in self.gaps)


def tiers(groups: list[Group]) -> Tiers:
    """Split groups by urgency; order inside each tier is kept."""
    return Tiers(
        urgent=[g for g in groups if g.urgency == OVERDUE],
        soon=[g for g in groups if g.urgency == DUE],
        gaps=[g for g in groups if g.urgency == MISSING],
    )


def split(user: User, found: list[Attention]) -> tuple[list[Attention], list[Attention]]:
    """(shown, hidden by this user's "Мэдлээ"). Keys of items that are gone simply never match."""
    hidden_keys = set(AttentionDismissal.objects.filter(user=user).values_list("key", flat=True))
    return [a for a in found if a.key not in hidden_keys], [a for a in found if a.key in hidden_keys]


@dataclass
class Box:
    """Everything the attention box shows for one user: what is shown and hidden, the groups, and the box tone."""

    shown: list[Attention]
    hidden: list[Attention]
    groups: list[Group]
    tiers: Tiers

    @property
    def tone(self) -> str:
        """Overdue items make the tone "urgent", due items "soon", and anything else "calm"."""
        if self.tiers.urgent_count:
            return "urgent"
        if self.tiers.soon_count:
            return "soon"
        return "calm"


def box(user: User, found: list[Attention]) -> Box:
    """The attention box for `found` (sorted items from `items`): the user's dismissals applied, then grouped."""
    shown, hidden = split(user, found)
    groups = group(shown)
    return Box(shown=shown, hidden=hidden, groups=groups, tiers=tiers(groups))


def dismiss(user: User, item: Attention) -> None:
    if item.employee is None:  # a system reminder stays until the setting is fixed; a dismissal needs an employee
        return
    AttentionDismissal.objects.get_or_create(user=user, key=item.key, defaults={"employee": item.employee})


def restore(user: User, item: Attention) -> None:
    AttentionDismissal.objects.filter(user=user, key=item.key).delete()
