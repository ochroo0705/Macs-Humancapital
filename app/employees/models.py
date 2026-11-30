import os
import uuid
from datetime import date
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from logs import foldtext
from macs.models import Department as Department
from macs.models import EducRow as EducRow
from macs.models import Employee as Employee
from macs.models import Position as Position
from macs.models import PresentRow as PresentRow

from employees import history_range
from employees.exact_money import ExactMoneyField
from employees.history_range import Span
from employees.self_edit import APPROVAL_DEFAULT
from employees.validators import normalize_register_no as normalize_register_no
from employees.validators import validate_register_no as validate_register_no


class BloodRh(models.TextChoices):
    POS = "+", "Rh+"
    NEG = "-", "Rh−"


class EmployeeExt(models.Model):
    """HR-only data for a production employee (spec §3). One row per employee_id."""

    employee = models.OneToOneField(
        Employee, primary_key=True, on_delete=models.PROTECT, related_name="ext", db_constraint=True
    )
    prior_service_months = models.PositiveSmallIntegerField("Өмнөх ажилласан сар", default=0)
    probation_end = models.DateField("Туршилтын хугацаа дуусах", null=True, blank=True)
    blood_rh = models.CharField("Rh хүчин зүйл", max_length=1, choices=BloodRh.choices, blank=True)
    living_standard = models.CharField("Амьжиргааны түвшин", max_length=100, blank=True)
    setup_required = models.BooleanField(default=False)
    is_pensioner = models.BooleanField("Тэтгэврийн настай", default=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="Нэвтрэх эрх",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="employee_ext",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        db_table = "employees_employeeext"

    def __str__(self) -> str:
        return f"HR мэдээлэл: {self.employee}"


def ensure_ext(employee: Employee) -> EmployeeExt:
    ext, _ = EmployeeExt.objects.get_or_create(employee=employee)
    return ext


def ext_of(employee: Employee) -> EmployeeExt | None:
    """The HR row of a production employee, or None when HR has never touched them."""
    return getattr(employee, "ext", None)  # the reverse one-to-one raises AttributeError when missing


class DepartmentExt(models.Model):
    department = models.OneToOneField(Department, primary_key=True, on_delete=models.PROTECT, related_name="ext")
    active = models.BooleanField("Идэвхтэй", default=True)

    class Meta:
        db_table = "employees_departmentext"

    def __str__(self) -> str:
        return f"HR мэдээлэл: {self.department}"


class PositionExt(models.Model):
    position = models.OneToOneField(Position, primary_key=True, on_delete=models.PROTECT, related_name="ext")
    active = models.BooleanField("Идэвхтэй", default=True)

    class Meta:
        db_table = "employees_positionext"

    def __str__(self) -> str:
        return f"HR мэдээлэл: {self.position}"


class EducationExt(models.Model):
    """HR-only details of a production education row (educ). Keyed by educ_id; no DB constraint (D-017)."""

    educ = models.OneToOneField(
        EducRow,
        primary_key=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name="ext",
    )
    school = models.CharField("Сургууль", max_length=200, blank=True)
    field = models.CharField("Мэргэжил", max_length=150, blank=True)
    graduation_year = models.PositiveSmallIntegerField("Төгссөн он", null=True, blank=True)

    class Meta:
        db_table = "employees_educationext"

    def __str__(self) -> str:
        return f"HR мэдээлэл: боловсрол {self.educ_id}"


class GiftExt(models.Model):
    """HR-only details of a production gift row (given_present). Keyed by present_id; no DB constraint (D-017)."""

    present = models.OneToOneField(
        PresentRow,
        primary_key=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name="ext",
    )
    note = models.CharField("Тайлбар", max_length=200, blank=True)

    class Meta:
        db_table = "employees_giftext"

    def __str__(self) -> str:
        return f"HR мэдээлэл: бэлэг {self.present_id}"


class EmployeeType(models.TextChoices):
    FULL_TIME = "full_time", "Үндсэн, бүтэн цаг"
    PART_TIME = "part_time", "Хагас цаг"
    CONTRACT = "contract", "Гэрээт"
    INTERN = "intern", "Дадлагжигч"


class ContractType(models.TextChoices):
    OPEN_ENDED = "open_ended", "Хугацаагүй"
    FIXED_TERM = "fixed_term", "Хугацаатай"


class JobStatus(models.TextChoices):
    ACTIVE = "active", "Ажиллаж байгаа"
    LONG_LEAVE = "long_leave", "Урт хугацааны чөлөөтэй"
    LEFT = "left", "Ажлаас гарсан"


class ChangeType(models.TextChoices):
    HIRE = "hire", "Ажилд авсан"
    OPENING = "opening", "Эхлэл (MACS-аас)"
    CORRECTION = "correction", "Засвар"
    TRANSFER = "transfer", "Шилжүүлсэн"
    PROMOTION = "promotion", "Дэвшүүлсэн"
    DEMOTION = "demotion", "Бууруулсан"
    SALARY_CHANGE = "salary_change", "Цалин өөрчилсөн"
    CONTRACT = "contract", "Гэрээ сунгасан/өөрчилсөн"
    LEAVE_START = "leave_start", "Урт чөлөө эхэлсэн"
    LEAVE_RETURN = "leave_return", "Чөлөөнөөс буцсан"
    TERMINATION = "termination", "Ажлаас чөлөөлсөн"
    REHIRE = "rehire", "Дахин ажилд авсан"


class EventType(models.TextChoices):
    TRANSFER = "transfer", "Шилжүүлэх"
    PROMOTION = "promotion", "Дэвшүүлэх"
    DEMOTION = "demotion", "Бууруулах"
    SALARY_CHANGE = "salary_change", "Цалин өөрчлөх"
    CONTRACT = "contract", "Гэрээ сунгах / өөрчлөх"
    LEAVE_START = "leave_start", "Урт чөлөө эхлэх"
    LEAVE_RETURN = "leave_return", "Буцаж ирэх"
    TERMINATION = "termination", "Ажлаас чөлөөлөх"
    REHIRE = "rehire", "Дахин ажилд авах"

    @property
    def change_type(self) -> str:
        """The ChangeType with the same value."""
        return str(ChangeType(self.value).value)


class LeaveKind(models.TextChoices):
    MATERNITY = "maternity", "Жирэмсний амралт"
    CHILDCARE = "childcare", "Хүүхэд асрах чөлөө"
    UNPAID = "unpaid", "Цалингүй чөлөө"


class EventQuerySet(models.QuerySet["Event"]):
    def applied(self) -> "EventQuerySet":
        """Events whose HR order is signed (applied_at set). Waiting events are excluded."""
        return self.filter(applied_at__isnull=False)


class Event(models.Model):
    """An HR event (transfer, promotion, ...). Never deleted; cancelling removes its history rows."""

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="events")
    type = models.CharField("Төрөл", max_length=20, choices=EventType.choices)
    effective = models.DateField("Хүчинтэй огноо")
    reason = models.CharField("Шалтгаан", max_length=100, blank=True)
    note = models.TextField("Тайлбар", blank=True)
    # Termination only: the production leaving-reason list (macs.FiredReason); `reason` keeps the long-leave kind.
    fired_reason = models.ForeignKey(
        "macs.FiredReason",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Ажлаас гарсан шалтгаан",
    )
    # Long leave only: planned, for reminders; the actual return is its own event (scoping D-012).
    expected_return = models.DateField("Буцах төлөвлөсөн огноо", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    cancel_reason = models.CharField("Цуцлах шалтгаан", max_length=200, blank=True)
    pension = models.BooleanField("Тэтгэвэрт гарсан", default=False)
    # Set when the HR order is signed and the change takes effect; null = waiting for signature.
    applied_at = models.DateTimeField("Гарын үсэг зурсан огноо", null=True, blank=True)
    # The proposed change while it waits for signature: {"job": {...}, "salary": "<str>" | null}.
    proposed = models.JSONField("Санал болгосон өөрчлөлт", null=True, blank=True)

    objects = EventQuerySet.as_manager()

    class Meta:
        verbose_name = "Өөрчлөлт"
        verbose_name_plural = "Өөрчлөлтүүд"
        ordering = ["-effective", "-id"]

    def __str__(self) -> str:
        return f"{self.employee.code} {self.get_type_display()} {self.effective}"

    def status(self, today: date) -> str:
        if self.cancelled_at is not None:
            return "cancelled"
        if self.applied_at is None:
            return "awaiting_signature"
        return "scheduled" if self.effective > today else "effective"


class OrderType(models.IntegerChoices):
    HIRED = 1, "Ажилд орсон"
    DEPARTMENT = 2, "Хэлтэс, салбар шилжсэн"
    POSITION = 3, "Албан тушаал сольсон"
    FIRED = 4, "Ажлаас гарсан"
    PENSION = 5, "Тэтгэвэрт гарсан"
    TYPE_CHANGED = 6, "Төрөл солигдсон"


class OrderState(models.TextChoices):
    PENDING = "pending", "Дугаар оруулаагүй"
    REGISTERED = "registered", "Бүртгэсэн"
    SIGNED = "signed", "Гарын үсэгтэй"
    CANCELLED = "cancelled", "Цуцалсан"


class OrderFileStorage(FileSystemStorage):
    """Order files live under settings.ORDER_FILES_ROOT, read on every access (not cached),
    so tests can override the setting after the models are loaded."""

    @property
    def base_location(self) -> str:
        return str(settings.ORDER_FILES_ROOT)

    @property
    def location(self) -> str:
        return os.path.abspath(self.base_location)


def order_storage() -> FileSystemStorage:
    return OrderFileStorage()


class OrderTemplate(models.Model):
    """The install's own Word template of one order type (D-053). No file = the bundled starter template."""

    order_type = models.IntegerField("Тушаалын төрөл", choices=OrderType.choices, unique=True)
    file = models.FileField("Загварын файл (.docx)", storage=order_storage, upload_to="templates/", blank=True)
    show_letterhead = models.BooleanField("Бланк дээр гаргах", default=True)
    updated_at = models.DateTimeField("Шинэчилсэн", auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        verbose_name = "Тушаалын загвар"
        verbose_name_plural = "Тушаалын загварууд"
        ordering = ["order_type"]
        default_permissions = ("change", "view")

    def __str__(self) -> str:
        return str(OrderType(self.order_type).label)

    @classmethod
    def ensure_all(cls) -> None:
        """One row per order type, so the admin lists all six even before anything is uploaded."""
        for order_type in OrderType.values:
            cls.objects.get_or_create(order_type=order_type)

    @classmethod
    def letterhead_on(cls, order_type: int) -> bool:
        """Whether an order of this type is printed on the letterhead. No row or no file (the bundled starter)
        always has it; an uploaded file has the stored switch."""
        row = cls.objects.filter(order_type=order_type).first()
        if row is None or not row.file:
            return True
        return bool(row.show_letterhead)


class HrOrder(models.Model):
    """An HR order (тушаал) tied to one change or to the hire."""

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="hr_orders")
    event = models.OneToOneField(Event, null=True, blank=True, on_delete=models.PROTECT, related_name="order")
    is_hire = models.BooleanField(default=False)
    order_type = models.SmallIntegerField("Тушаалын төрөл", choices=OrderType.choices)
    state = models.CharField("Төлөв", max_length=12, choices=OrderState.choices, default=OrderState.REGISTERED)
    number = models.CharField("Тушаалын дугаар", max_length=10, blank=True)
    number_key = models.CharField(max_length=10, blank=True)
    date = models.DateField("Тушаалын огноо", null=True, blank=True, db_column="order_date")
    summary = models.CharField("Агуулга", max_length=50, blank=True)
    issued_by = models.CharField("Гаргасан", max_length=25, blank=True)
    file = models.FileField("Файл", storage=order_storage, upload_to="%Y/", blank=True)
    command_id = models.IntegerField(null=True, blank=True)
    history_id = models.IntegerField(null=True, blank=True)
    cancel_reason = models.CharField("Цуцлах шалтгаан", max_length=200, blank=True)
    cancel_order_no = models.CharField("Цуцалсан тушаалын дугаар", max_length=10, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Тушаал"
        verbose_name_plural = "Тушаалууд"
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(event__isnull=False, is_hire=False) | models.Q(event__isnull=True, is_hire=True)),
                name="hrorder_event_xor_hire",
            )
        ]

    def __str__(self) -> str:
        return f"{self.employee_id} {self.get_order_type_display()} {self.number}"


class OrderAttachment(models.Model):
    """An extra file attached to an HR order (тушаалын хавсралт). The order's own `file` stays the signed copy."""

    order = models.ForeignKey(HrOrder, on_delete=models.CASCADE, related_name="attachments", verbose_name="Тушаал")
    file = models.FileField("Хавсралтын файл", storage=order_storage, upload_to="%Y/attachments/")
    original_name = models.CharField("Файлын нэр", max_length=200)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Хавсаргасан хэрэглэгч",
    )
    uploaded_at = models.DateTimeField("Хавсаргасан огноо", auto_now_add=True)

    class Meta:
        verbose_name = "Тушаалын хавсралт"
        verbose_name_plural = "Тушаалын хавсралтууд"
        ordering = ["uploaded_at", "pk"]

    def __str__(self) -> str:
        return self.original_name


class SavedSignature(models.Model):
    """The signature image one HR user saved, to sign orders on screen. Personal data: the file lives in the
    private order store, and deleting the row (or the user) deletes the file too."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_signature",
        verbose_name="Хэрэглэгч",
    )
    image = models.FileField("Гарын үсгийн зураг", storage=order_storage, upload_to="signatures/")
    updated_at = models.DateTimeField("Шинэчилсэн", auto_now=True)

    class Meta:
        verbose_name = "Хадгалсан гарын үсэг"
        verbose_name_plural = "Хадгалсан гарын үсгүүд"
        default_permissions = ()

    def __str__(self) -> str:
        return str(self.user)


@receiver(post_delete, sender=SavedSignature, dispatch_uid="employees_saved_signature_file_removed")
def _remove_saved_signature_file(sender: type[SavedSignature], instance: SavedSignature, **kwargs: Any) -> None:
    if instance.image:
        instance.image.delete(save=False)


class OrderSigning(models.Model):
    """The record that an HR order was signed on screen: who signed, how, and the signature image.
    The signer's name is copied here, so it stays when the user account is later deleted."""

    class Method(models.TextChoices):
        SAVED = "saved", "Хадгалсан гарын үсэг"
        DRAWN = "drawn", "Шинээр зурсан гарын үсэг"

    order = models.OneToOneField(
        HrOrder,
        on_delete=models.PROTECT,
        related_name="signing",
        verbose_name="Тушаал",
    )
    signer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Гарын үсэг зурсан хэрэглэгч",
    )
    signer_name = models.CharField("Гарын үсэг зурсан нэр", max_length=100)
    signed_at = models.DateTimeField("Гарын үсэг зурсан огноо")
    method = models.CharField("Арга", max_length=8, choices=Method.choices)
    image = models.FileField("Гарын үсгийн зураг", storage=order_storage, upload_to="signing/%Y/")
    pdf_sha256 = models.CharField("Тушаалын PDF-ийн хэш", max_length=64)

    class Meta:
        verbose_name = "Тушаалын гарын үсэг"
        verbose_name_plural = "Тушаалын гарын үсгүүд"
        default_permissions = ()

    def __str__(self) -> str:
        return f"{self.order_id} {self.signer_name}"


class EventProdRow(models.Model):
    """The production rows an event wrote, so cancelling can remove exactly those (spec §4)."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="prod_rows")
    movement_id = models.IntegerField(null=True, blank=True)
    history_id = models.IntegerField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.event_id}: {self.movement_id}/{self.history_id}"


def contract_errors(
    contract_type: str, start: date | None, end: date | None, employee_type: str | None = None
) -> dict[str, str]:
    """The contract rule shared by the hire form, corrections and job-change events.
    An open-ended contract has no end date (callers clear it); a fixed-term one must have one.
    An intern is always fixed-term: the end date is the planned end of the internship."""
    if employee_type == EmployeeType.INTERN and contract_type != ContractType.FIXED_TERM:
        return {"contract_type": "Дадлагжигч хугацаатай гэрээтэй байна."}
    if contract_type == ContractType.FIXED_TERM and end is None:
        return {"contract_end": "Хугацаатай гэрээнд дуусах огноог заавал оруулна."}
    if start and end and end < start:
        return {"contract_end": "Гэрээ дуусах огноо эхлэх огнооноос өмнө байж болохгүй."}
    return {}


class JobRecord(models.Model):
    """One period of position/department/status. Written only by services.history."""

    JOB_FIELDS = (
        "position",
        "department",
        "manager",
        "employee_type",
        "emptype",
        "status",
        "contract_type",
        "contract_no",
        "contract_start",
        "contract_end",
    )

    employee = models.ForeignKey(Employee, verbose_name="Ажилтан", on_delete=models.PROTECT, related_name="job_records")
    start_date = models.DateField("Эхлэх огноо")
    end_date = models.DateField("Дуусах огноо", null=True, blank=True)
    position = models.ForeignKey(Position, verbose_name="Албан тушаал", on_delete=models.PROTECT)
    department = models.ForeignKey(Department, verbose_name="Хэлтэс", on_delete=models.PROTECT)
    manager = models.ForeignKey(
        Employee, verbose_name="Шууд удирдлага", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    employee_type = models.CharField("Ажилтны төрөл", max_length=20, choices=EmployeeType.choices)
    emptype = models.SmallIntegerField(
        "Ажилтны төрлийн код",
        null=True,
        blank=True,
        choices=[
            (1, "Үндсэн"),
            (3, "Ажлаас гарсан"),
            (5, "Гэрээт (хугацаатай)"),
            (6, "Тэтгэвэрт гарсан"),
            (9, "Туршилтын"),
        ],
    )
    status = models.CharField("Төлөв", max_length=20, choices=JobStatus.choices, default=JobStatus.ACTIVE)
    contract_type = models.CharField("Гэрээний төрөл", max_length=20, choices=ContractType.choices)
    contract_no = models.CharField("Гэрээний дугаар", max_length=10, blank=True)
    contract_start = models.DateField("Гэрээ эхлэх", null=True, blank=True)
    contract_end = models.DateField("Гэрээ дуусах", null=True, blank=True)
    change_type = models.CharField("Өөрчлөлтийн төрөл", max_length=20, choices=ChangeType.choices)
    event = models.ForeignKey(
        Event, verbose_name="Өөрчлөлт", null=True, blank=True, on_delete=models.PROTECT, related_name="job_records"
    )
    note = models.TextField("Тайлбар", blank=True)
    created_at = models.DateTimeField("Бүртгэсэн огноо", auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Бүртгэсэн",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name = "Ажлын түүх"
        verbose_name_plural = "Ажлын түүх"
        ordering = ["employee", "-start_date"]
        constraints = [models.UniqueConstraint(fields=["employee", "start_date"], name="job_record_one_start")]

    def __str__(self) -> str:
        return f"{self.employee.code} {self.period}"

    @property
    def period(self) -> Span:
        """Read-only view of the period as plain dates. Write it with history_range.set_span."""
        return history_range.get_span(self)

    def clean(self) -> None:
        if self.contract_type == ContractType.OPEN_ENDED:
            self.contract_end = None
        if errors := contract_errors(self.contract_type, self.contract_start, self.contract_end, self.employee_type):
            raise ValidationError(errors)


class SalaryRecord(models.Model):
    """One period of base salary. Protected by macs.view_salary."""

    employee = models.ForeignKey(
        Employee, verbose_name="Ажилтан", on_delete=models.PROTECT, related_name="salary_records"
    )
    start_date = models.DateField("Эхлэх огноо")
    end_date = models.DateField("Дуусах огноо", null=True, blank=True)
    base_salary = ExactMoneyField("Үндсэн цалин")
    change_type = models.CharField("Өөрчлөлтийн төрөл", max_length=20, choices=ChangeType.choices)
    event = models.ForeignKey(
        Event, verbose_name="Өөрчлөлт", null=True, blank=True, on_delete=models.PROTECT, related_name="salary_records"
    )
    note = models.TextField("Тайлбар", blank=True)
    created_at = models.DateTimeField("Бүртгэсэн огноо", auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Бүртгэсэн",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name = "Цалингийн түүх"
        verbose_name_plural = "Цалингийн түүх"
        ordering = ["employee", "-start_date"]
        constraints = [models.UniqueConstraint(fields=["employee", "start_date"], name="salary_record_one_start")]

    def __str__(self) -> str:
        return f"{self.employee.code} {self.period}"

    @property
    def period(self) -> Span:
        """Read-only view of the period as plain dates. Write it with history_range.set_span."""
        return history_range.get_span(self)


class HistoryLock(models.Model):
    """One row per employee. Every history write updates it first (history_range.lock_employee): on Firebird a
    writer cannot see another writer's uncommitted period, so this UPDATE is what makes two writers wait or fail.
    `employee_id` is a plain integer on purpose: HR tables never hold a database foreign key to a MACS table."""

    employee_id = models.IntegerField(unique=True)
    counter = models.IntegerField(default=0)

    class Meta:
        default_permissions = ()

    def __str__(self) -> str:
        return f"{self.employee_id}: {self.counter}"


class ActivityKind(models.TextChoices):
    CREATED = "created", "Үүсгэсэн"
    CHANGED = "changed", "Өөрчилсөн"
    ADDED = "added", "Нэмсэн"
    DELETED = "deleted", "Устгасан"
    CANCELLED = "cancelled", "Цуцалсан"
    CORRECTION = "correction", "Засвар"
    HISTORY = "history", "Огноотой өөрчлөлт"
    NOTE = "note", "Тэмдэглэл"


class AppendOnlyQuerySet(models.QuerySet["ActivityEntry"]):
    def update(self, **kwargs: Any) -> int:
        raise PermissionError("Activity log is append-only")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise PermissionError("Activity log is append-only")


PERSONAL_FIELDS = frozenset(
    {
        "register_no",
        "birth_date",
        "gender",
        "clan_name",
        "citizenship",
        "foreign_emp",
        "nationality",
        "passport_no",
        "marital_status",
        "private_phone",
        "phone2",
        "prior_service_years",
        "prior_service_months",
        "blood_type",
        "blood_rh",
        "social_origin",
        "military_service",
        "housing_condition",
        "living_standard",
        "car_ownership",
        "clothing_size",
        "shoe_size",
        "elected_position",
    }
)
# Fields whose changes are logged as personal-tab entries. A superset of PERSONAL_FIELDS: the education fields are on
# the personal tab (sections.SECTIONS) but are not personal *permissions* (views use PERSONAL_FIELDS for that).
PERSONAL_LOG_FIELDS = PERSONAL_FIELDS | frozenset({"education_level", "academic_degree"})

EXT_FIELDS = frozenset(
    {
        "prior_service_months",
        "probation_end",
        "blood_rh",
        "living_standard",
    }
)


class AttentionDismissal(models.Model):
    """One user's "Мэдлээ" on one Анхаарах item. The key holds the item's text, so a changed
    item (new date, now overdue) is a different key and shows again (scoping D-013)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="attention_dismissal_once")]

    def __str__(self) -> str:
        return self.key


# Messages of the writers whose activity header shows the message, not the first changed field (audit-logs task 12).
# The personal-list writer (employees.services.personal_writes) writes "<list>: <verb> — <summary>" with one of
# PERSONAL_LIST_VERBS. The leave writers (leave.services) and the holiday recount start their message with one of
# LEAVE_HEADER_STARTS. Writers build their messages from these constants.
PERSONAL_ADDED = "нэмсэн"
PERSONAL_UPDATED = "засварласан"
PERSONAL_DELETED = "устгасан"
PERSONAL_LIST_VERBS = (PERSONAL_ADDED, PERSONAL_UPDATED, PERSONAL_DELETED)
LEAVE_RECORDED = "Чөлөө бүртгэсэн"
LEAVE_EDITED = "Чөлөө засварласан"
LEAVE_CANCELLED = "Чөлөө цуцалсан"
LEAVE_MISTAKE_REMOVED = "Буруу бүртгэсэн тул хассан"
LEAVE_BALANCE_EDITED = "Амралтын эрх засварласан"
LEAVE_REQUESTED = "Чөлөө хүссэн"
LEAVE_REQUEST_STEP_APPROVED = "Чөлөөний хүсэлтийн шат батлагдсан"
LEAVE_REQUEST_APPROVED = "Чөлөөний хүсэлт батлагдсан"
LEAVE_REQUEST_REJECTED = "Чөлөөний хүсэлт татгалзсан"
LEAVE_REQUEST_WITHDRAWN = "Чөлөөний хүсэлт буцаасан"
HOLIDAY_RECOUNT = "Баярын өдөр өөрчлөгдсөн тул дахин тооцсон"
LEAVE_HEADER_STARTS = (
    LEAVE_RECORDED,
    LEAVE_EDITED,
    LEAVE_CANCELLED,
    LEAVE_MISTAKE_REMOVED,
    LEAVE_BALANCE_EDITED,
    LEAVE_REQUESTED,
    LEAVE_REQUEST_STEP_APPROVED,
    LEAVE_REQUEST_APPROVED,
    LEAVE_REQUEST_REJECTED,
    LEAVE_REQUEST_WITHDRAWN,
    HOLIDAY_RECOUNT,
)


class ActivityEntry(models.Model):
    """Chatter entry. Never edited or deleted (spec §4)."""

    employee = models.ForeignKey(Employee, verbose_name="Ажилтан", on_delete=models.PROTECT, related_name="activity")
    at = models.DateTimeField("Огноо", auto_now_add=True, db_column="at_time")
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Хэн", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    kind = models.CharField("Төрөл", max_length=20, choices=ActivityKind.choices)
    message = models.TextField("Мессеж")
    changes = models.JSONField("Өөрчлөлтүүд", default=list, blank=True)  # [{"field", "old", "new"}]
    change_text = models.TextField(blank=True, default="", editable=False)  # folded copy of changes, for search
    sensitive = models.BooleanField(
        "Цалингийн мэдээлэл", default=False, db_column="is_sensitive"
    )  # salary data: hidden without view_salary
    # Personal-tab data: hidden without view_personal (or own record)
    personal = models.BooleanField("Хувийн мэдээлэл", default=False)
    order = models.ForeignKey(  # set on entries about one HR order: its own history (the «Түүх» pop-up)
        HrOrder, verbose_name="Тушаал", null=True, blank=True, on_delete=models.PROTECT, related_name="activity"
    )

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = "Үйл ажиллагааны бүртгэл"
        verbose_name_plural = "Үйл ажиллагааны бүртгэл"
        ordering = ["-at", "-id"]

    def __str__(self) -> str:
        return f"{self.employee.code} {self.get_kind_display()}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.pk is not None:
            raise PermissionError("Activity log is append-only")
        self.change_text = foldtext.change_text(self.changes)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PermissionError("Activity log is append-only")

    @property
    def header_change(self) -> dict[str, str] | None:
        """The change the activity header shows: the first one, or None when the header shows the message.

        Entries of an HR order show their message. So do the Task 12 writers: their changes are shown in the
        drawer, but their header stays the message as before.
        """
        if not self.changes or self.order_id:
            return None
        if self.message.startswith(LEAVE_HEADER_STARTS):
            return None
        if any(f": {verb} — " in self.message for verb in PERSONAL_LIST_VERBS):
            return None
        first: dict[str, str] = self.changes[0]
        return first


class SetupItem(models.Model):
    """One ticked onboarding step (services.setup.ITEMS). Absence = not done."""

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="setup_items")
    key = models.CharField(max_length=30)
    done_at = models.DateTimeField(auto_now_add=True)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [models.UniqueConstraint(fields=["employee", "key"], name="setup_item_unique")]

    def __str__(self) -> str:
        return f"{self.employee.code} {self.key}"


class DailySync(models.Model):
    """One row (pk 1): the calendar day the daily MACS sync last ran. See employees/daily_sync.py."""

    day = models.DateField(null=True, db_column="sync_day")

    class Meta:
        db_table = "employees_dailysync"

    def __str__(self) -> str:
        return f"Last daily sync: {self.day}"


def default_approval_fields() -> list[str]:
    """The approval list of a fresh install: the spec's approval defaults, sorted so the stored value is stable."""
    return sorted(APPROVAL_DEFAULT)


# Letterhead presets (the company settings page). The logo width in mm per size; the height follows the picture.
LETTERHEAD_LOGO_MM = {"small": 20, "medium": 30, "large": 45}
LETTERHEAD_LOGO_PLACES = [
    ("left", "Логоны зүүн талд, текст баруун талд"),
    ("right", "Логоны баруун талд, текст зүүн талд"),
    ("top", "Лого дээр, текст доор"),
    ("logo_only", "Зөвхөн лого"),
]
LETTERHEAD_ALIGNS = [("left", "Зүүн"), ("center", "Голлуулах"), ("right", "Баруун")]
LETTERHEAD_SIZES = [("small", "Жижиг"), ("medium", "Дунд"), ("large", "Том")]


class CompanySettings(models.Model):
    """Single row (pk=1) of company details, edited in the admin: used by HR orders (print header, issued-by)."""

    name = models.CharField("Байгууллагын нэр", max_length=100, blank=True)
    director_name = models.CharField(
        "Захирлын нэр", max_length=25, blank=True, help_text="Тушаал гаргасан албан тушаалтны анхны утга."
    )

    # Which changes need an HR order (D-052). Off = the change applies on its date with no order step (the
    # organisation keeps that order on paper). All on by default: nothing changes until an admin turns one off.
    order_hired = models.BooleanField(
        "Ажилд орсон", default=True, help_text="Хөдөлмөрийн практикт ажилд авах нь тушаалаар батлагддаг."
    )
    order_department = models.BooleanField("Хэлтэс, салбар шилжсэн", default=True)
    order_position = models.BooleanField("Албан тушаал сольсон", default=True)
    order_fired = models.BooleanField(
        "Ажлаас гарсан", default=True, help_text="Хөдөлмөрийн практикт ажлаас чөлөөлөх нь тушаалаар батлагддаг."
    )
    order_pension = models.BooleanField("Тэтгэвэрт гарсан", default=True)
    order_type_changed = models.BooleanField("Төрөл солигдсон", default=True)

    # Hire and rehire are refused when the position has no free slot (position + branch + year) in the budget
    # table. Off by default: with "no row = zero slots", switching it on at upgrade would stop all hiring.
    enforce_position_slots = models.BooleanField(
        "Орон тоогоор хязгаарлах",
        default=False,
        help_text=(
            "Идэвхжүүлвэл албан тушаал, салбар, оны орон тоо дүүрсэн үед ажилд авах, дахин авахыг хориглоно "
            "(орон тоог давах эрхтэй хэрэглэгч шалтгаан бичиж зөвшөөрч болно). "
            "Орон тооны мөр байхгүй бол орон тоо 0 гэж үзнэ."
        ),
    )

    # Which optional modules an admin has switched on or off (accounts/modules.py): a JSON object {key: true|false}.
    # A module not named here is on, so an install that never opens the page keeps every module.
    modules = models.TextField("Модулиуд", default="{}", blank=True)

    # Employee self-form (Ажилтны өөрийн маягт): the links, the consent text and the retention period.
    selfform_base_url = models.URLField(
        "Маягтын хаяг",
        max_length=200,
        blank=True,
        help_text="Ажилтанд илгээх холбоосын үндсэн хаяг, жишээ нь https://hr.example.mn",
    )
    selfform_notice = models.TextField(
        "Зөвшөөрлийн текст",
        blank=True,
        help_text="Ажилтан маягт илгээхдээ хүлээн зөвшөөрөх мэдэгдэл.",
    )
    selfform_retention_days = models.PositiveSmallIntegerField(
        "Хадгалах хугацаа (хоног)",
        default=30,
        help_text="Баталгаажуулаагүй маягтын өгөгдлийг энэ хугацааны дараа автоматаар устгана.",
    )
    selfform_default_hours = models.PositiveSmallIntegerField(
        "Холбоосын хугацаа (цаг)",
        default=72,
        help_text="Ажилтны маягтын холбоос анх үүсгэхдээ хүчинтэй байх цаг.",
    )
    # Contract and probation ends this many days ahead count as «дөхсөн» (near) in the assistant and the reports.
    soon_days = models.PositiveSmallIntegerField(
        "«Дөхсөн» гэж тооцох хоног",
        default=30,
        help_text=(
            "Гэрээ эсвэл туршилтын хугацаа дуусах хугацаанд хэдэн хоногийн өмнөөс «дөхсөн» гэж тооцохыг заана. "
            "1-365 хоног."
        ),
    )
    # Off by default: the assistant answers from governed SQL views only when an admin switches this on.
    governed_sql_enabled = models.BooleanField(
        "Өгөгдлөөс шууд хариулах (SQL)",  # needs native read
        default=False,
        help_text=(  # needs native read
            "Идэвхжүүлвэл туслах өгөгдлийн санд зөвхөн унших SQL асуулгаар хариулж чадна. "
            "Асуулга хэрэглэгчийн өөрийн эрхийн хүрээнд ажиллана."
        ),
    )
    # On by default: department, position, manager and base salary can be corrected from the reports (with a reason).
    report_corrections = models.BooleanField(
        "Тайлангаас засвар хийх",
        default=True,
        help_text="Тайлангийн хүснэгтээс хэлтэс, албан тушаал, удирдлага, цалинг засвараар (шалтгаантай) өөрчлөх.",
    )
    # Own-info edit (spec own-info-edit): the eligible personal fields listed here wait for an HR approval; the other
    # eligible fields are saved at once. Read through self_edit.approval_fields(), which keeps only ELIGIBLE names.
    self_edit_approval_fields = models.JSONField("Баталгаажуулалт шаардах талбарууд", default=default_approval_fields)

    # Letterhead (бланк) at the top of HR order PDFs. The logo is stored beside the order files; the text lines and
    # the presets are drawn by the PDF renderer, not kept in the .docx templates.
    letterhead_logo = models.FileField(
        "Бланкны лого",
        storage=order_storage,
        upload_to="letterhead/",
        blank=True,
        help_text="PNG эсвэл JPG, 2 МБ-аас ихгүй.",
    )
    letterhead_lines = models.TextField(
        "Бланкны мөрүүд",
        blank=True,
        help_text=(
            "Хаяг, утас, имэйл, регистрийн дугаар гэх мэт. Нэг мөрөнд нэг мэдээлэл. "
            "{company_name} гэж бичвэл байгууллагын нэр, {director_name} гэж бичвэл захирлын нэр орно."
        ),
    )
    letterhead_logo_place = models.CharField(
        "Логоны байрлал", max_length=10, choices=LETTERHEAD_LOGO_PLACES, default="left"
    )
    letterhead_text_align = models.CharField(
        "Текстийн байрлал", max_length=6, choices=LETTERHEAD_ALIGNS, default="left"
    )
    letterhead_logo_size = models.CharField("Логоны хэмжээ", max_length=6, choices=LETTERHEAD_SIZES, default="medium")
    letterhead_rule = models.BooleanField("Бланкны доор зураас зурах", default=True)
    letterhead_every_page = models.BooleanField(
        "Хуудас бүрт давтах", default=False, help_text="Үгүй бол бланк зөвхөн эхний хуудсанд гарна."
    )

    ORDER_FLAGS = {
        OrderType.HIRED.value: "order_hired",
        OrderType.DEPARTMENT.value: "order_department",
        OrderType.POSITION.value: "order_position",
        OrderType.FIRED.value: "order_fired",
        OrderType.PENSION.value: "order_pension",
        OrderType.TYPE_CHANGED.value: "order_type_changed",
    }

    class Meta:
        verbose_name = "Байгууллагын тохиргоо"
        verbose_name_plural = "Байгууллагын тохиргоо"
        default_permissions = ("change", "view")
        permissions = [
            ("manage_position_slots", "Орон тооны төлөвлөгөө засах"),
            ("override_position_slots", "Орон тоо дүүрсэн үед ажилд авахыг зөвшөөрөх"),
        ]

    def __str__(self) -> str:
        # The admin success message («… амжилттай») names the row with this: show the company once it is set.
        return self.name or "Байгууллагын тохиргоо"

    @classmethod
    def get(cls) -> "CompanySettings":
        row, _ = cls.objects.get_or_create(pk=1)
        return row

    def requires_order(self, order_type: int) -> bool:
        """Whether a change of this order type goes through an HR order in this install."""
        return bool(getattr(self, self.ORDER_FLAGS[order_type]))

    def letterhead_text(self) -> list[str]:
        """The letterhead lines with the company and director names filled in; lines left empty are dropped."""
        lines: list[str] = []
        for raw in self.letterhead_lines.splitlines():
            text = raw.replace("{company_name}", self.name).replace("{director_name}", self.director_name).strip()
            if text:
                lines.append(text)
        return lines


STAFF_IMPORT_DATE_FORMATS = [
    ("iso", "ОО-СС-ӨӨ (2026-01-31)"),
    ("slash", "ОО/СС/ӨӨ (2026/01/31)"),
    ("dmy", "ӨӨ.СС.ОО (31.01.2026)"),
]


class ProfileChangeRequest(models.Model):
    """An employee's change to personal fields that HR must approve (spec own-info-edit). The values are keyed by the
    form's field names. At most one request per employee is open (pending); the others are kept as history."""

    class Status(models.TextChoices):
        PENDING = "pending", "Хүлээгдэж буй"
        APPROVED = "approved", "Батлагдсан"
        REJECTED = "rejected", "Татгалзсан"
        WITHDRAWN = "withdrawn", "Цуцалсан"

    employee = models.ForeignKey(
        "macs.Employee",
        verbose_name="Ажилтан",
        on_delete=models.PROTECT,
        related_name="profile_requests",
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Хүсэлт гаргасан хэрэглэгч",
        on_delete=models.PROTECT,
        related_name="+",
    )
    values = models.JSONField("Шинэ утгууд", default=dict, db_column="new_values")  # "values" is a Firebird word
    status = models.CharField("Төлөв", max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField("Үүсгэсэн огноо", auto_now_add=True)
    updated_at = models.DateTimeField("Шинэчилсэн огноо", auto_now=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Шийдвэрлсэн хэрэглэгч",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    decided_at = models.DateTimeField("Шийдвэрлсэн огноо", null=True, blank=True)
    note = models.CharField("Тэмдэглэл", max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["employee"],
                condition=models.Q(status="pending"),
                name="one_open_profile_request",
            ),
        ]

    def __str__(self) -> str:
        return f"Profile change request {self.pk} ({self.get_status_display()})"


class StaffImportSettings(models.Model):
    """Single row (pk=1): the saved column mapping, fixed values and date format of the staff Excel import,
    so the next import starts from the last one."""

    mapping = models.JSONField("Баганы холбоо", default=dict, blank=True)  # normalised heading -> field key
    defaults = models.JSONField("Тогтмол утгууд", default=dict, blank=True)  # field key -> value string
    date_format = models.CharField("Огнооны хэлбэр", max_length=10, choices=STAFF_IMPORT_DATE_FORMATS, default="iso")

    class Meta:
        verbose_name = "Ажилтны excel импортын тохиргоо"
        verbose_name_plural = "Ажилтны excel импортын тохиргоо"
        default_permissions = ("change", "view")

    def __str__(self) -> str:
        return "Ажилтны excel импортын тохиргоо"

    @classmethod
    def get(cls) -> "StaffImportSettings":
        row, _ = cls.objects.get_or_create(pk=1)
        return row


class StaffImportDraft(models.Model):
    """One uploaded staff Excel file on its way through the import: the file bytes, the chosen sheet and
    column mapping, and the counts once it is imported."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Импортлосон хэрэглэгч",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField("Оруулсан огноо", auto_now_add=True)
    filename = models.CharField("Файлын нэр", max_length=200)
    data = models.BinaryField("Excel файл")
    sheet = models.CharField("Хуудас", max_length=31, blank=True)
    header_rows = models.PositiveSmallIntegerField("Толгойн мөрийн тоо", default=1)
    mapping = models.JSONField("Баганы холбоо", default=dict, blank=True)  # column index (str) -> field key
    defaults = models.JSONField("Тогтмол утгууд", default=dict, blank=True)  # field key -> value string
    date_format = models.CharField("Огнооны хэлбэр", max_length=10, choices=STAFF_IMPORT_DATE_FORMATS, default="iso")
    state = models.CharField(
        "Төлөв",
        max_length=10,
        choices=[("uploaded", "Оруулсан"), ("running", "Импортолж буй"), ("imported", "Импортолсон")],
        default="uploaded",
    )
    created_count = models.PositiveIntegerField("Нэмэгдсэн", default=0)
    duplicate_count = models.PositiveIntegerField("Давхардсан", default=0)
    rejected_count = models.PositiveIntegerField("Алдаатай", default=0)
    rejected_file = models.BinaryField("Алдаатай мөрийн файл", null=True, blank=True)
    list_results = models.JSONField("Жагсаалтын хуудсын үр дүн", default=dict, blank=True)  # kind -> [added, refused]
    started_at = models.DateTimeField("Импорт эхэлсэн огноо", null=True, blank=True)
    finished_at = models.DateTimeField("Дууссан огноо", null=True, blank=True)

    class Meta:
        verbose_name = "Ажилтны excel импорт"
        verbose_name_plural = "Ажилтны excel импорт"
        default_permissions = ()

    def __str__(self) -> str:
        return self.filename


class SelfFormStatus(models.TextChoices):
    OPEN = "open", "Нээлттэй"
    SUBMITTED = "submitted", "Илгээсэн"
    CONFIRMED = "confirmed", "Баталгаажсан"
    REJECTED = "rejected", "Татгалзсан"
    REVOKED = "revoked", "Цуцалсан"


class SelfFormInvitation(models.Model):
    """One employee self-form link: the employee fills in their own details, HR reviews and confirms them.
    The token is the only key the employee has; it is random and unique."""

    token = models.CharField("Токен", max_length=64, unique=True)
    label = models.CharField("Хэнд зориулсан", max_length=100)
    branch = models.ForeignKey(
        "macs.Branch",
        verbose_name="Салбар",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    status = models.CharField("Төлөв", max_length=10, choices=SelfFormStatus.choices, default=SelfFormStatus.OPEN)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Үүсгэсэн хэрэглэгч",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField("Үүсгэсэн огноо", auto_now_add=True)
    expires_at = models.DateTimeField("Дуусах огноо")
    answers = models.TextField("Хариулт", default="{}")  # JSON text: the employee's answers, by field key
    photo_b64 = models.TextField("Зураг", blank=True, default="")
    hr_note = models.TextField("HR тэмдэглэл", blank=True, default="")
    submitted_at = models.DateTimeField("Илгээсэн огноо", null=True, blank=True)
    consented_at = models.DateTimeField("Зөвшөөрсөн огноо", null=True, blank=True)
    consent_text = models.TextField("Зөвшөөрлийн текст", blank=True, default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Хянасан хэрэглэгч",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    reviewed_at = models.DateTimeField("Хянасан огноо", null=True, blank=True)
    reject_reason = models.TextField("Буцаасан шалтгаан", blank=True, default="")
    employee = models.ForeignKey(
        "macs.Employee",
        verbose_name="Ажилтан",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    purged_at = models.DateTimeField("Устгасан огноо", null=True, blank=True)

    class Meta:
        verbose_name = "Ажилтны маягтын урилга"
        verbose_name_plural = "Ажилтны маягтын урилга"
        default_permissions = ()
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return self.label
