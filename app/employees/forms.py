import json
from datetime import date
from decimal import Decimal
from typing import Any, Literal, cast

from accounts.models import User
from django import forms
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db.models import F, Func, Model, Q, Value
from django.db.models.functions import Upper
from django.forms.models import fields_for_model, model_to_dict
from django.urls import reverse
from django.utils import timezone
from lists.models import DEATH, MeaningfulEntry
from lists.quick import mark_addable
from macs.dialect import is_firebird
from macs.models import (
    AcademicDegree,
    BirthPlace,
    Branch,
    City,
    ContactType,
    Country,
    DisciplineType,
    District,
    DriverType,
    EducationLevel,
    FamilyRelation,
    FiredReason,
    ForeignLanguage,
    LanguageLevel,
    MaterialHelpType,
    NazgRow,
    PresentType,
    ProfessionType,
    QualificationType,
    SpecEduType,
    TalentKind,
)

from employees.access import branch_choices, branch_required, default_branch, manager_choices
from employees.images import MAX_UPLOAD_BYTES, shrink_photo
from employees.models import (
    EXT_FIELDS,
    CompanySettings,
    ContractType,
    Department,
    Employee,
    EmployeeExt,
    EmployeeType,
    EventType,
    JobRecord,
    Position,
)
from employees.money import MoneyField
from employees.scope import manager_error
from employees.services import slots
from employees.services.events import ALLOWED_FIELDS, REASON_CHOICES, SALARY_TYPES
from employees.services.history import job_on
from employees.services.orders import ISSUED_BY_MAX as ORDER_ISSUED_BY_MAX
from employees.services.orders import NUMBER_MAX as ORDER_NUMBER_MAX
from employees.services.orders import NUMBER_REQUIRED
from employees.services.orders import SUMMARY_MAX as ORDER_SUMMARY_MAX
from employees.services.personal_writes import COMPLAINT_KINDS, COMPLAINT_TYPES, PAY_TYPES, TR_TYPES
from employees.services.slot_page import MAX_YEAR, MIN_YEAR
from employees.services.slot_page import exists_message as _exists_message
from employees.slot_kind import MAIN, TEMPORARY
from employees.validators import normalize_register_no, validate_register_no

ORDER_FILE_MAGIC = (b"%PDF-", bytes([0xFF, 0xD8, 0xFF]), bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10]))
INPUT = "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"


DJANGO_EMPTY_LABEL = "---------"


def _blank_empty_label(field: forms.Field) -> None:
    """Show an empty entry, not Django's "---------" placeholder (docs/UI_RULES.md §2)."""
    if isinstance(field, forms.ModelChoiceField):
        if field.empty_label == DJANGO_EMPTY_LABEL:
            field.empty_label = ""
    elif isinstance(field, forms.ChoiceField):
        # Django builds these lazily (BlankChoiceIterator); a list is stored so the label is fixed.
        choices = cast("list[tuple[Any, Any]]", field.choices)
        field.choices = [(v, "" if v == "" and label == DJANGO_EMPTY_LABEL else label) for v, label in choices]


class StyledForm(forms.Form):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        mark_addable(self.fields)
        for field in self.fields.values():
            _blank_empty_label(field)
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault("class", INPUT)
            if isinstance(field.widget, forms.Textarea) and field.widget.attrs.get("rows") == "10":
                # Django's default is 10 rows; start small and grow with the text.
                field.widget.attrs["rows"] = "2"
                field.widget.attrs.pop("cols", None)
                field.widget.attrs["class"] += " resize-none [field-sizing:content] min-h-[2.5rem]"
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(attrs={"type": "date", "class": INPUT}, format="%Y-%m-%d")


class StyledModelForm(forms.ModelForm, StyledForm):  # type: ignore[type-arg]
    pass


EMPLOYEE_FIELDS = [
    "family_name",
    "given_name",
    "clan_name",
    "register_no",
    "birth_date",
    "gender",
    "work_phone",
    "private_phone",
    "phone2",
    "email",
    "citizenship",
    "nationality",
    "passport_no",
    "marital_status",
    "first_hire_date",
    "prior_service_years",
    "prior_service_months",
    "work_conditions",
    "work_schedule",
    "probation_end",
    "job_type",
    "job_figure",
    "second_position",
    "office",
    "section",
]
OTHER_FIELDS = [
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
    "education_level",
    "academic_degree",
]
REQUIRED = {
    "family_name",
    "given_name",
    "register_no",
    "birth_date",
    "gender",
    "work_phone",
    "first_hire_date",
    "work_conditions",
}
# Birth place lives in its own production table (birth_place), not on the employee row.
BIRTH_FIELDS = ("birth_city", "birth_district", "birth_place_text")


class EmployeeForm(StyledForm):
    """Employee fields over the production columns and the HR extension (EmployeeExt)."""

    photo = forms.ImageField(label="Зураг", required=False)
    photo_clear = forms.BooleanField(label="Зураг устгах", required=False)

    # user=None leaves the branch picker unscoped; every view passes the user. A branch-limited user gets their own
    # branches plus the employee's current one, so a value outside the limit that is already stored stays valid.
    def __init__(
        self, data: Any = None, files: Any = None, *, employee: Employee | None = None, user: User | None = None
    ) -> None:
        self.employee = employee
        self.user = user
        initial: dict[str, Any] = {}
        if employee is not None:
            initial = model_to_dict(employee, fields=[f for f in EMPLOYEE_FIELDS + OTHER_FIELDS if f not in EXT_FIELDS])
            ext = getattr(employee, "ext", None)
            if ext is not None:
                initial |= model_to_dict(ext, fields=list(EXT_FIELDS))
            # Legacy rows may hold no job form; production's own default is "Main" (үндсэн).
            initial["job_figure"] = initial.get("job_figure") or "Main"
            initial |= {
                "code": employee.code or "",
                "branch": employee.branch_id,
                "foreign_emp": employee.foreign_emp,
                "sector_years": employee.sector_years,
            }
            place = BirthPlace.objects.filter(employee=employee).order_by("id").first()
            if place is not None:
                initial |= {
                    "birth_city": place.city_id,
                    "birth_district": place.district_id,
                    "birth_place_text": place.description or "",
                }
        super().__init__(data, files, initial=initial)
        names = EMPLOYEE_FIELDS + OTHER_FIELDS
        column_fields = fields_for_model(Employee, fields=[n for n in names if n not in EXT_FIELDS])
        ext_fields = fields_for_model(EmployeeExt, fields=[n for n in names if n in EXT_FIELDS])
        built = {**column_fields, **ext_fields}
        photo, clear = self.fields.pop("photo"), self.fields.pop("photo_clear")
        for name in names:
            field = built[name]
            field.required = name in REQUIRED
            self.fields[name] = field
        self.fields["first_hire_date"].help_text = "Байгууллагад анх орсон өдөр; дахин орсон бол эхний огноо"
        self.register_optional = employee is not None and not employee.register_no and bool(employee.passport_no)
        if employee is not None:
            self._relax_stored_blanks(initial)
        self.fields["birth_city"] = forms.ModelChoiceField(
            City.objects.all(), label="Төрсөн аймаг, хот", required=False
        )
        self.fields["birth_city"].widget.attrs["data-placeholder"] = "Аймаг, хот…"
        self.fields["birth_district"] = forms.ModelChoiceField(
            District.objects.select_related("city"), label="Төрсөн сум, дүүрэг", required=False
        )
        self.fields["birth_district"].widget.attrs["data-placeholder"] = "Сум, дүүрэг…"
        self.fields["birth_place_text"] = forms.CharField(
            label="Төрсөн газар",
            max_length=50,
            required=False,
            widget=forms.TextInput(attrs={"placeholder": "Тодруулга"}),
        )
        self.fields["photo"], self.fields["photo_clear"] = photo, clear
        if employee is not None:  # the hire form sets the code itself and does not show these
            self._add_edit_fields()
        mark_addable(self.fields)
        for field in self.fields.values():
            _blank_empty_label(field)
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault("class", INPUT)
            if isinstance(field.widget, forms.Textarea) and field.widget.attrs.get("rows") == "10":
                field.widget.attrs["rows"] = "2"
                field.widget.attrs.pop("cols", None)
                field.widget.attrs["class"] += " resize-none [field-sizing:content] min-h-[2.5rem]"
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(attrs={"type": "date", "class": INPUT}, format="%Y-%m-%d")

    def _relax_stored_blanks(self, initial: dict[str, Any]) -> None:
        """Editing an existing employee: a required field that is blank in the stored row is not required on this save,
        so an imported person (a foreign worker has no register number) can still be edited. The register number is
        optional only when the person has a passport number. Creating a new employee is not affected."""
        for name in REQUIRED:
            if name == "register_no":
                self.fields[name].required = not self.register_optional
            elif initial.get(name) in (None, ""):
                self.fields[name].required = False

    def clean_register_no(self) -> str | None:
        raw = self.cleaned_data.get("register_no") or ""
        if not raw.strip() and self.register_optional:
            return None  # passport-only person: no register number, stored as empty
        value = normalize_register_no(raw)
        # A number already on the row is kept, even when another row shares it (old duplicates in MACS).
        if self.employee is not None and value == normalize_register_no(self.employee.register_no or ""):
            return self.employee.register_no
        validate_register_no(value)
        # Stored rows may hold unnormalised numbers (e.g. "уб 99112233"): compare normalised to normalised.
        if is_firebird():
            # Firebird has no REGEXP_REPLACE, and a space can sit inside the digits, so no SQL substring is certain to
            # find every stored spelling. Every stored number is read (a short text column, one query) and normalised
            # here. At a few thousand employees this is a few milliseconds per hire save.
            others = Employee.objects.exclude(register_no__isnull=True)
            if self.employee is not None:
                others = others.exclude(pk=self.employee.pk)
            clash_found = any(
                normalize_register_no(stored) == value for stored in others.values_list("register_no", flat=True)
            )
        else:
            clash = Employee.objects.annotate(
                register_norm=Func(
                    Upper(F("register_no")), Value(r"\s+"), Value(""), Value("g"), function="regexp_replace"
                )
            ).filter(register_norm=value)
            if self.employee is not None:
                clash = clash.exclude(pk=self.employee.pk)
            clash_found = clash.exists()
        if clash_found:
            raise forms.ValidationError("Энэ регистрийн дугаартай ажилтан аль хэдийн бүртгэлтэй.")
        return value

    def _add_edit_fields(self) -> None:
        """QC 4b, 4c: the code, the foreign flag, the branch and the years in sector, edited on the employee page."""
        built = fields_for_model(Employee, fields=["code", "branch"])
        code = built["code"]
        code.error_messages["max_length"] = "Ажилтны код 10 тэмдэгтээс ихгүй байх ёстой."
        self.fields["code"] = code
        self.fields["branch"] = built["branch"]  # branch_ident has a FK in production: no dangling ids
        # Existing MACS values the inputs cannot express must survive an unrelated save (QC 4 review).
        employee = self.employee
        assert employee is not None
        if self.user is not None:
            allowed = branch_choices(self.user).values("pk")
            self.fields["branch"].queryset = Branch.objects.filter(  # type: ignore[attr-defined]
                Q(pk__in=allowed) | Q(pk=employee.branch_id)
            )
            if branch_required(self.user):
                # A branch-limited user may not clear the branch of a person who has one. A person without a stored
                # branch stays optional, so a legacy row can still be edited.
                self.fields["branch"].required = employee.branch_id is not None
        foreign_choices = [("", "—"), ("1", "Тийм"), ("0", "Үгүй")]
        if employee.foreign_emp not in (None, 0, 1):  # an unknown old value stays selectable
            foreign_choices.append((str(employee.foreign_emp), str(employee.foreign_emp)))
        self.fields["foreign_emp"] = forms.TypedChoiceField(
            label="Гадаад иргэн", choices=foreign_choices, coerce=int, empty_value=None, required=False
        )
        self.fields["sector_years"] = forms.IntegerField(
            label="Салбарт ажилласан жил", min_value=min(0, employee.sector_years or 0), required=False
        )

    def clean_sector_years(self) -> int | None:
        # A field missing from the POST is not a change (same rule as the text fields); a blank one is refused.
        if self.employee is None or "sector_years" not in self.data:
            return self.employee.sector_years if self.employee is not None else None
        value: int | None = self.cleaned_data.get("sector_years")
        if value is None:
            raise forms.ValidationError("Салбарт ажилласан жилийг оруулна уу.")
        return value

    def clean_prior_service_years(self) -> int | None:
        # Production working_year is NOT NULL: on hire an empty or missing value means 0; on edit the sector_years
        # rule applies (missing = unchanged, blank = refused).
        value: int | None = self.cleaned_data.get("prior_service_years")
        if self.employee is None:
            return 0 if value is None else value
        if "prior_service_years" not in self.data:
            return self.employee.prior_service_years
        if value is None:
            raise forms.ValidationError("Өмнөх ажилласан жилийг оруулна уу.")
        return value

    def clean_code(self) -> str | None:
        if self.employee is not None and "code" not in self.data:
            return self.employee.code  # not posted: no change (a NULL code stays NULL)
        value = (self.cleaned_data.get("code") or "").strip()
        stored = (self.employee.code or "").strip() if self.employee is not None else ""
        # A code already on the row is kept as it is, even when another row shares it (old duplicates in MACS).
        if value == stored and self.employee is not None:
            return self.employee.code  # unchanged: keep the stored value exactly (spaces, NULL included)
        if value == stored:
            return value
        if not value:
            raise forms.ValidationError("Ажилтны кодыг хоосон орхиж болохгүй.")
        clash = Employee.objects.filter(code__iexact=value)
        if self.employee is not None:
            clash = clash.exclude(pk=self.employee.pk)
        if clash.exists():
            raise forms.ValidationError("Энэ ажилтны код аль хэдийн бүртгэлтэй байна.")
        return value

    def clean_job_figure(self) -> str:
        # Required on the old screen; the dropdown has no empty choice, so a missing value means the default.
        return self.cleaned_data.get("job_figure") or "Main"

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        city, district = data.get("birth_city"), data.get("birth_district")
        if (district or data.get("birth_place_text")) and city is None:
            self.add_error("birth_city", "Төрсөн аймаг, хотыг сонгоно уу.")
        elif city is not None and district is None:
            self.add_error("birth_district", "Сум, дүүрэг сонгоогүй байна.")  # old screen: a city needs a district
        elif city is not None and district is not None and district.city_id != city.pk:
            self.add_error("birth_district", "Энэ сум, дүүрэг сонгосон аймаг, хотод харьяалагдахгүй.")
        return data

    def birth_place(self) -> tuple[City | None, District | None, str] | None:
        """(city, district, text) when the birth place was changed, else None. A None city clears it."""
        if not any(n in self.changed_data and n in self.data for n in BIRTH_FIELDS):
            return None
        data = self.cleaned_data
        return data.get("birth_city"), data.get("birth_district"), data.get("birth_place_text") or ""

    def clean_photo(self) -> Any:
        photo = self.cleaned_data.get("photo")
        if not isinstance(photo, UploadedFile):
            return None
        if photo.size and photo.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError(f"Зургийн хэмжээ {MAX_UPLOAD_BYTES // (1024 * 1024)} МБ-аас ихгүй байх ёстой.")
        return shrink_photo(photo)

    def photo_bytes(self) -> bytes | Literal[False] | None:
        """New JPEG bytes, None when the photo is unchanged, False when it is cleared."""
        if self.cleaned_data.get("photo_clear"):
            return False
        photo = self.cleaned_data.get("photo")
        return photo.read() if photo is not None else None

    def values(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """(production column values, ext values) for the changed fields."""
        # A text field missing from the POST is not a change (it would blank the stored value).
        changed = [
            n
            for n in self.changed_data
            if n not in ("photo", "photo_clear", *BIRTH_FIELDS)
            and (n in self.data or isinstance(self.fields[n].widget, forms.CheckboxInput))
        ]
        columns = {n: self.cleaned_data[n] for n in changed if n not in EXT_FIELDS}
        ext = {n: self.cleaned_data[n] for n in changed if n in EXT_FIELDS}
        return columns, ext


HirePersonForm = EmployeeForm


class SalaryInsuranceForm(StyledForm):
    """Salary and insurance fields. All are production columns on Employee (saved through macs_writes)."""

    def __init__(self, *args: Any, employee: Employee | None = None, **kwargs: Any) -> None:
        names = [
            "account_no",
            "bank",
            "social_insurance_no",
            "health_insurance_no",
            "insured_category",
            "taxpayer_no",
            "has_disability",
        ]
        if employee is not None:
            kwargs.setdefault("initial", model_to_dict(employee, fields=names))
        super().__init__(*args, **kwargs)
        # Labels and size limits come from the Employee columns; the form styling mirrors StyledForm.
        built = fields_for_model(Employee, fields=names)
        for name in names:
            built[name].required = False
            self.fields[name] = built[name]
        mark_addable(self.fields)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault("class", INPUT)
        self.employee = employee


class JobCorrectionForm(StyledModelForm):
    reason = forms.CharField(label="Засварын шалтгаан", widget=forms.Textarea(attrs={"rows": 2}))

    class Meta:
        model = JobRecord
        fields = list(JobRecord.JOB_FIELDS)

    # user=None leaves the picker unscoped: only tests and management commands may omit it; every view passes the user.
    def __init__(self, *args: Any, user: User | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["position"].queryset = Position.objects.filter(  # type: ignore[attr-defined]
            ~Q(ext__active=False) | Q(pk=self.instance.position_id)
        )
        self.fields["department"].queryset = Department.objects.filter(  # type: ignore[attr-defined]
            ~Q(ext__active=False) | Q(pk=self.instance.department_id)
        )
        if user is None:
            self.fields["manager"].queryset = Employee.objects.exclude(  # type: ignore[attr-defined]
                pk=self.instance.employee_id
            )
        else:  # the people this user may see, plus the current manager (scope §5)
            choices = manager_choices(user, self.instance.manager)
            self.fields["manager"].queryset = choices.exclude(  # type: ignore[attr-defined]
                pk=self.instance.employee_id
            )

    def clean(self) -> dict[str, Any]:
        """Shows a manager loop early; history.correct_job refuses it again (the service is the authority)."""
        cleaned = super().clean() or {}
        manager = cleaned.get("manager")
        period = self.instance.period
        start = period.lower if period is not None else None
        if manager is not None and start is not None and manager.pk != self.instance.manager_id:
            message = manager_error(self.instance.employee_id, manager.pk, start)
            if message is not None:
                self.add_error("manager", message)
        return cleaned


class SalaryCorrectionForm(StyledForm):
    amount = MoneyField(label="Үндсэн цалин")
    reason = forms.CharField(label="Засварын шалтгаан", widget=forms.Textarea(attrs={"rows": 2}))


class SetSalaryForm(StyledForm):
    effective = forms.DateField(label="Хэдээс")
    amount = MoneyField(label="Үндсэн цалин")


def slot_override_field() -> forms.CharField:
    """Shown only to holders of employees.override_position_slots (a posted value without the right is ignored)."""
    return forms.CharField(
        label="Орон тооны хязгаарыг давах шалтгаан",
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={"class": INPUT}),
    )


class HireJobForm(StyledModelForm):
    start = forms.DateField(label="Ажилд орох огноо", help_text="Одоогийн ажлын гэрээ эхэлсэн өдөр")
    branch = forms.ModelChoiceField(Branch.objects.all(), label="Ажилладаг салбар", required=False)

    class Meta:
        model = JobRecord
        fields = list(JobRecord.JOB_FIELDS)

    # user=None leaves the picker unscoped: only tests and management commands may omit it; every view passes the user.
    def __init__(self, *args: Any, user: User | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["position"].queryset = Position.objects.exclude(ext__active=False)  # type: ignore[attr-defined]
        self.fields["department"].queryset = Department.objects.exclude(ext__active=False)  # type: ignore[attr-defined]
        if user is not None:  # a new hire has no current manager, so only the people this user may see
            self.fields["manager"].queryset = manager_choices(user)  # type: ignore[attr-defined]
            self.fields["branch"].queryset = branch_choices(user)  # type: ignore[attr-defined]
            self.fields["branch"].required = branch_required(user)  # a branch-limited hirer must pick one
            default = default_branch(user)  # the hirer's own branch, pre-selected on a fresh form
            self.fields["branch"].initial = default.pk if default is not None else None
        self.fields["status"].initial = "active"
        if user is not None and user.has_perm("employees.override_position_slots"):
            self.fields["slot_override"] = slot_override_field()


class HireExtrasForm(StyledForm):
    base_salary = MoneyField(label="Үндсэн цалин", required=False)
    create_login = forms.BooleanField(label="Нэвтрэх эрх үүсгэх", required=False)
    username = forms.CharField(label="Нэвтрэх нэр", required=False, max_length=150)

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if data.get("create_login"):
            username = (data.get("username") or "").strip()
            if not username:
                self.add_error("username", "Нэвтрэх нэрийг бичнэ үү.")
            elif User.objects.filter(username=username).exists():
                self.add_error("username", "Ийм нэвтрэх нэр аль хэдийн байна.")
        return data


class CreateLoginForm(StyledForm):
    username = forms.CharField(
        label="Нэвтрэх нэр",
        max_length=150,
        error_messages={"required": "Нэвтрэх нэрийг бичнэ үү."},
    )


# Django has no Mongolian text for this check; the order service uses the same wording.
MAX_LENGTH_MESSAGE = "%(limit_value)d тэмдэгтээс хэтрэхгүй."


class CancelEventForm(StyledForm):
    reason = forms.CharField(label="Цуцлах шалтгаан", max_length=200, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args: Any, signed: bool = False, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if signed:  # a signed order is only undone by another order, so its number is required
            self.fields["cancel_order_no"] = forms.CharField(
                label="Цуцлах шинэ тушаалын дугаар",
                max_length=ORDER_NUMBER_MAX,
                widget=forms.TextInput(attrs={"class": INPUT}),
                error_messages={
                    "required": "Гарын үсэгтэй тушаалыг цуцлахад цуцлах шинэ тушаалын дугаар заавал.",
                    "max_length": MAX_LENGTH_MESSAGE,
                },
            )


class OrderFieldsForm(StyledForm):
    """Number, date, text and issuer of an order. Embedded (prefix "order") in the change and hire forms, and the edit
    pop-up. `required=True` (the hire form and the edit pop-up) makes the number required. `date_required=True` (the
    edit pop-up only) makes the date required too. The change form cannot know whether its change needs an order before
    it is saved, so there the service refuses a blank number when one is needed. Elsewhere a blank date is the
    effective date of the change (or the hire date)."""

    has_suggest = True  # templates put the «Санал болгох» button beside the number

    number = forms.CharField(label="Тушаалын дугаар", max_length=ORDER_NUMBER_MAX, required=False)
    date = forms.DateField(label="Тушаалын огноо", required=False)
    summary = forms.CharField(label="Агуулга", max_length=ORDER_SUMMARY_MAX, required=False)
    issued_by = forms.CharField(label="Гаргасан", max_length=ORDER_ISSUED_BY_MAX, required=False)

    def __init__(self, *args: Any, required: bool = False, date_required: bool = False, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if required:  # the number (D-083)
            self.fields["number"].required = True
            self.fields["number"].error_messages["required"] = NUMBER_REQUIRED
        if date_required:  # the edit pop-up: a registered order always has its date
            self.fields["date"].required = True
            self.fields["date"].error_messages["required"] = "Тушаалын огноог оруулна уу."
        for name in ("number", "summary", "issued_by"):
            self.fields[name].error_messages["max_length"] = MAX_LENGTH_MESSAGE
        self.fields["issued_by"].help_text = ""
        if not self.is_bound and not self.initial.get("issued_by"):
            self.initial["issued_by"] = CompanySettings.get().director_name[:ORDER_ISSUED_BY_MAX]

    def add_service_errors(self, errors: dict[str, str]) -> None:
        """Show service errors (keys `number`, `order_number`, `__all__`...) on this form's fields."""
        for key, message in errors.items():
            name = key.removeprefix("order_")
            self.add_error(name if name in self.fields else None, message)


class MultipleFileInput(forms.ClearableFileInput):
    """Several files at once: the `multiple` box, and a list of files from the request (Django's documented pattern)."""

    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """A field of several files. Each file is cleaned as one file; an empty list is the required error, since there is
    no single file to check. Always returns a list."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("widget", MultipleFileInput(attrs={"multiple": True}))
        super().__init__(*args, **kwargs)

    def clean(self, data: Any, initial: Any = None) -> list[UploadedFile]:
        single_file_clean = super().clean
        items = list(data) if isinstance(data, list | tuple) else [data]
        if not any(items):
            if self.required:
                raise forms.ValidationError(self.error_messages["required"], code="required")
            return []
        return [single_file_clean(item, initial) for item in items if item]


def _order_file_problem(upload: UploadedFile) -> str | None:
    """Why an order file is refused (its size, then its first bytes: PDF, JPEG or PNG), or None when it is fine."""
    limit = int(settings.ORDER_FILE_MAX_MB) * 1024 * 1024
    if upload.size is not None and upload.size > limit:
        return f"Файл хэт том байна (дээд хэмжээ {settings.ORDER_FILE_MAX_MB} MB)."
    head = upload.read(8)
    upload.seek(0)
    if not any(head.startswith(magic) for magic in ORDER_FILE_MAGIC):
        return "Зөвхөн PDF, JPG эсвэл PNG файл оруулна уу."
    return None


class OrderUploadForm(StyledForm):
    """The files attached to an order: each one a PDF, JPEG or PNG checked by its first bytes (not its name) and by
    size. Several files at once; the form is valid only when every one of them passes."""

    # the field is named `files`: Django keeps the posted data in `self.files`, which the field does not touch
    files = MultipleFileField(label="Файлууд (PDF, JPG, PNG)")  # type: ignore[assignment]

    def clean_files(self) -> list[UploadedFile]:
        uploads: list[UploadedFile] = self.cleaned_data["files"]
        problems = [problem for upload in uploads if (problem := _order_file_problem(upload))]
        if problems:
            raise forms.ValidationError(list(dict.fromkeys(problems)))
        return uploads


def _posted_day(value: Any) -> date | None:
    """An ISO date typed in a form (the effective date), or None when it is empty or not a date."""
    try:
        return date.fromisoformat(value) if isinstance(value, str) and value else None
    except ValueError:
        return None


def _job_field(name: str) -> forms.Field:
    if name == "position":
        return forms.ModelChoiceField(Position.objects.exclude(ext__active=False), label="Албан тушаал")
    if name == "department":
        return forms.ModelChoiceField(Department.objects.exclude(ext__active=False), label="Хэлтэс")
    if name == "manager":
        return forms.ModelChoiceField(Employee.objects.all(), label="Шууд удирдлага", required=False)
    if name == "employee_type":
        return forms.ChoiceField(choices=EmployeeType.choices, label="Ажилтны төрөл")
    if name == "emptype":
        return forms.TypedChoiceField(
            choices=[("", "—"), (1, "Үндсэн"), (5, "Гэрээт (хугацаатай)"), (9, "Туршилтын")],
            coerce=int,
            empty_value=None,
            required=False,
            label="Ажилтны төрлийн код",
            help_text="Ажилтны төрөл: үндсэн, гэрээт (хугацаатай) эсвэл туршилтын.",
        )
    if name == "contract_type":
        return forms.ChoiceField(choices=ContractType.choices, label="Гэрээний төрөл")
    if name == "contract_no":
        return forms.CharField(label="Гэрээний дугаар", max_length=10, required=False)
    if name == "contract_start":
        return forms.DateField(label="Гэрээ эхлэх", required=False)
    return forms.DateField(label="Гэрээ дуусах", required=False)


class EventForm(StyledForm):
    """One form per event type, built from the fields the type may change (services.events)."""

    # user=None leaves the picker unscoped: only tests and management commands may omit it; every view passes the user.
    def __init__(
        self,
        type: str,
        *args: Any,
        with_salary: bool = False,
        start_missing: tuple[str, ...] = (),
        user: User | None = None,
        employee: Employee | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.type = type
        # QC 3c: "died" is only recorded when the Lists meaning for death is set; warn on the form.
        self.death_unset = type == EventType.TERMINATION and MeaningfulEntry.get(DEATH) is None
        self.job_fields = ALLOWED_FIELDS[type]
        self.with_salary = with_salary and type in SALARY_TYPES
        fields: dict[str, forms.Field] = {"effective": forms.DateField(label="Хүчинтэй огноо")}
        for name in start_missing:  # QC 1d: the MACS row has no placement, so the first event must give it
            start = _job_field(name)
            start.label = "Одоогийн хэлтэс" if name == "department" else "Одоогийн албан тушаал"
            fields[f"start_{name}"] = start
        for name in self.job_fields:
            fields[name] = _job_field(name)
        if user is not None and "manager" in fields and employee is not None:
            # Shows the manager in force on this date: the one out-of-scope person admitted (at most one).
            # Scope §5: the people this user may see, plus the manager in force on the effective date.
            day = _posted_day(self.data.get("effective")) if self.is_bound else None
            if day is None and isinstance(self.initial.get("effective"), date):
                day = self.initial["effective"]
            job = job_on(employee, day or timezone.localdate())
            fields["manager"].queryset = manager_choices(user, job.manager if job is not None else None)  # type: ignore[attr-defined]
        if self.with_salary:
            fields["salary"] = MoneyField(label="Үндсэн цалин", required=type == EventType.SALARY_CHANGE)
        choices = REASON_CHOICES.get(type)
        if type == EventType.TERMINATION:
            fields["fired_reason"] = forms.ModelChoiceField(
                FiredReason.objects.all(),
                label="Ажлаас гарсан шалтгаан",
                error_messages={"required": "Жагсаалтаас шалтгаан сонгоно уу."},
            )
        elif choices is not None:
            fields["reason"] = forms.ChoiceField(choices=[("", "—"), *choices.choices], label="Шалтгаан")
        else:
            fields["reason"] = forms.CharField(
                label="Шалтгаан", max_length=100, required=type == EventType.DEMOTION, widget=forms.TextInput()
            )
        if type == EventType.LEAVE_START:
            fields["expected_return"] = forms.DateField(label="Буцах төлөвлөсөн огноо", required=False)
        if type in (EventType.TERMINATION, EventType.CONTRACT):
            fields["pension"] = forms.BooleanField(label="Тэтгэвэрт гарсан", required=False)
        fields["note"] = forms.CharField(label="Тайлбар", required=False, widget=forms.Textarea(attrs={"rows": 2}))
        for name, field in fields.items():
            field.widget.attrs.setdefault("class", INPUT)
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(attrs={"type": "date", "class": INPUT}, format="%Y-%m-%d")
            self.fields[name] = field
        if "emptype" in self.fields:  # an empty type keeps the stored one, except on a rehire (events.py:430-432)
            self.fields["emptype"].help_text += (
                " Хоосон үлдээвэл гэрээний төрлөөс хамаарч тогтоно."
                if type == EventType.REHIRE
                else " Хоосон үлдээвэл одоогийн төрөл хэвээр үлдэнэ."
            )
        if "fired_reason" in self.fields:
            mark_addable({"fired_reason": self.fields["fired_reason"]})  # typing, addable dropdown (UI_RULES §2a)
        if type == EventType.TERMINATION and user is not None and user.has_perm("checklists.override_offboarding"):
            self.fields["offboarding_override"] = forms.CharField(
                label="Жагсаалтыг алгасах шалтгаан",
                required=False,
                widget=forms.TextInput(attrs={"class": INPUT}),
            )
        if type == EventType.REHIRE and user is not None and user.has_perm("employees.override_position_slots"):
            self.fields["slot_override"] = slot_override_field()


# --- Personal tab: one form per row of the six personal lists (production tables, spec §4-§5) ---

PERSONAL_DATE_FIELDS = frozenset(
    {
        "birth_date",
        "startdate",
        "pdate",
        "start_date",
        "ending_date",
        "certify_date",
        "end_date",
        "sdate",
        "help_date",
        "award_date",
        "discipline_date",
        "discipline_enddate",
        "inserted_ognoo",
        "cdate",
        "sacking_date",
        "rank_date",
    }
)  # snapshot dates
PERSONAL_DECIMAL_FIELDS = frozenset(
    {"credit_score", "amount", "norm", "discipline_sal_percent", "addition_r"}
)  # snapshot values that are decimals
SMALLINT_MAX = 32767
INT_MAX = 2147483647


def _pk(value: Any) -> Any:
    return value.pk if isinstance(value, Model) else value


class PersonalRowForm(StyledForm):
    """Base for the six per-row forms of the personal tab.

    COLUMNS: (form field, model attname) for production columns. EXT: HR-only fields (education, gift).
    LOADED: every key of personal_writes.snapshot() for the row. The values the row had when the form was
    opened travel back as hidden loaded_<key> fields (JSON, so NULL and '' stay different) and the write
    layer refuses the save when they no longer match (stale check, spec §5).
    LISTS: (form field, Lists slug) for code lists the form needs; an empty one gets a notice in the modal.
    """

    COLUMNS: tuple[tuple[str, str], ...] = ()
    EXT: tuple[str, ...] = ()
    LOADED: tuple[str, ...] = ()
    LISTS: tuple[tuple[str, str], ...] = ()

    def __init__(self, *args: Any, adding: bool = False, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.adding = adding
        for name in self.LOADED:
            self.fields[f"loaded_{name}"] = forms.CharField(required=False, widget=forms.HiddenInput)

    @classmethod
    def from_snapshot(cls, snap: dict[str, Any], ext: dict[str, Any]) -> dict[str, Any]:
        """Initial values for the edit form: the visible fields plus the loaded values for the stale check."""
        initial: dict[str, Any] = {field: snap[attname] for field, attname in cls.COLUMNS}
        initial |= {name: ext.get(name) for name in cls.EXT}
        initial |= {f"loaded_{name}": json.dumps(snap[name], default=str) for name in cls.LOADED}
        return initial

    def snapshot(self) -> dict[str, Any]:
        """The loaded values posted back with the form; {} when one is missing or unreadable (counts as stale)."""
        out: dict[str, Any] = {}
        for name in self.LOADED:
            raw = self.data.get(f"loaded_{name}")
            if raw is None:
                return {}
            try:
                value = json.loads(raw)
                if name in PERSONAL_DATE_FIELDS and value is not None:
                    value = date.fromisoformat(value)
                elif name in PERSONAL_DECIMAL_FIELDS and value is not None:
                    value = Decimal(value)
            except (ValueError, TypeError):
                return {}
            out[name] = value
        return out

    def values(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """(production column values by attname, HR-only values) for the save."""
        cleaned = self.cleaned_data
        columns = {attname: _pk(cleaned[field]) for field, attname in self.COLUMNS}
        return columns, {name: cleaned[name] for name in self.EXT}

    def empty_lists(self) -> list[tuple[str, str]]:
        """(Lists slug, label) of each code list this form needs that has no entries yet."""
        return [
            (slug, str(self.fields[field].label))
            for field, slug in self.LISTS
            if not self.fields[field].queryset.exists()  # type: ignore[attr-defined]
        ]


class RelativeRowForm(PersonalRowForm):
    COLUMNS = (
        ("given_name", "given_name"),
        ("father_name", "father_name"),
        ("description", "description"),
        ("phone", "phone"),
        ("branch", "branch_id"),
        ("department", "department_id"),
        ("position", "position_id"),
    )
    LOADED = (
        "employee_id",
        "given_name",
        "father_name",
        "job",
        "phone",
        "description",
        "branch_id",
        "department_id",
        "position_id",
    )
    LISTS = ()

    given_name = forms.CharField(label="Нэр", max_length=20)
    father_name = forms.CharField(label="Эцэг/эхийн нэр", max_length=20, required=False, empty_value=None)
    description = forms.CharField(label="Ажилтны хэн болох", max_length=50)
    phone = forms.CharField(label="Утас", max_length=14, required=False, empty_value=None)
    branch = forms.ModelChoiceField(Branch.objects.all(), label="Ажилладаг салбар", required=False)
    department = forms.ModelChoiceField(Department.objects.all(), label="Хэлтэс", required=False)
    position = forms.ModelChoiceField(Position.objects.all(), label="Албан тушаал", required=False)


class BeforeWorkRowForm(PersonalRowForm):
    COLUMNS = (
        ("worked_place", "worked_place"),
        ("start_text", "start_text"),
        ("end_text", "end_text"),
        ("profession", "profession"),
        ("shaltgaan", "shaltgaan"),
        ("start_year", "start_year"),
        ("end_year", "end_year"),
    )
    LOADED = (
        "employee_id",
        "worked_place",
        "start_text",
        "end_text",
        "profession",
        "shaltgaan",
        "start_year",
        "end_year",
    )
    LISTS = ()

    worked_place = forms.CharField(
        label="Өмнө нь ажиллаж байсан газар", max_length=40, required=False, empty_value=None
    )
    start_text = forms.CharField(label="Орсон", max_length=20, required=False, empty_value=None)
    end_text = forms.CharField(label="Гарсан", max_length=20, required=False, empty_value=None)
    profession = forms.CharField(label="Мэргэжил", max_length=30, required=False, empty_value=None)
    shaltgaan = forms.CharField(label="Гарсан шалтгаан", max_length=30, required=False, empty_value=None)
    start_year = forms.IntegerField(label="Орсон он", min_value=0, max_value=SMALLINT_MAX)
    end_year = forms.IntegerField(label="Гарсан он", min_value=0, max_value=SMALLINT_MAX)


class SkillWorkRowForm(PersonalRowForm):
    COLUMNS = (
        ("description", "description"),
        ("norm", "norm"),
        ("department", "department_id"),
        ("sdate", "sdate"),
        ("comment", "comment"),
    )
    LOADED = ("employee_id", "description", "norm", "department_id", "sdate", "comment")
    LISTS = ()

    description = forms.CharField(label="Даалгавар", max_length=50, required=False, empty_value=None)
    norm = forms.DecimalField(label="Нормын тоо", max_digits=14, decimal_places=2, min_value=0)
    department = forms.ModelChoiceField(Department.objects.all(), label="Хэлтэс", required=False)
    sdate = forms.DateField(label="Огноо", required=False)
    comment = forms.CharField(label="Тайлбар", max_length=100, required=False, empty_value=None)


class FamilyRowForm(PersonalRowForm):
    COLUMNS = (
        ("relation", "relation_id"),
        ("given_name", "given_name"),
        ("surname", "surname"),
        ("birth_date", "birth_date"),
        ("job", "job"),
        ("phone", "phone"),
    )
    LOADED = ("employee_id", "relation_id", "given_name", "surname", "birth_date", "job", "phone")
    LISTS = (("relation", "family_relation"),)

    relation = forms.ModelChoiceField(FamilyRelation.objects.all(), label="Хамаарал")
    given_name = forms.CharField(label="Нэр", max_length=40)
    surname = forms.CharField(label="Овог", max_length=30, required=False, empty_value=None)
    birth_date = forms.DateField(label="Төрсөн огноо", required=False)
    job = forms.CharField(label="Ажил, албан тушаал", max_length=100, required=False, empty_value=None)
    phone = forms.CharField(label="Утас", max_length=14, required=False, empty_value=None)


def _known_country_pk(text: Any) -> int | None:
    """The Country id a stored country text names, or None when it is free text or an id that does not exist."""
    if isinstance(text, str) and text.strip().isdigit() and Country.objects.filter(pk=int(text.strip())).exists():
        return int(text.strip())
    return None


class EducationRowForm(PersonalRowForm):
    """Writes qualification (production). The country is a Country id, stored as its text.

    Legacy free text in country (for example "Монгол") cannot be picked from the list, so the form shows it
    blank and keeps the text in raw_country: it is written back unchanged unless the user picks a country.
    The stale check (LOADED) covers the whole row, so every production column stays as it was.
    """

    COLUMNS = (
        ("org_name", "org_name"),
        ("country", "country"),
        ("start_year", "start_year"),
        ("end_year", "end_year"),
        ("edu_level", "edu_level_id"),
        ("profession_type", "profession_type_id"),
        ("qualification_type", "qualification_type_id"),
        ("grade", "grade_id"),
        ("credit_score", "credit_score"),
        ("diplom_number", "diplom_number"),
    )
    LOADED = (
        "employee_id",
        "qualification_type_id",
        "profession_type_id",
        "org_name",
        "diplom_number",
        "start_date",
        "ending_date",
        "credit_score",
        "country",
        "edu_level_id",
        "grade_id",
        "start_year",
        "end_year",
    )
    LISTS = (
        ("country", "country"),
        ("edu_level", "education"),
        ("profession_type", "profession_type"),
        ("qualification_type", "qualification_type"),
        ("grade", "degree"),
    )

    org_name = forms.CharField(label="Сургуулийн нэр", max_length=60)
    country = forms.ModelChoiceField(Country.objects.all(), label="Улс", required=False)
    start_year = forms.IntegerField(label="Элссэн он", min_value=0, max_value=SMALLINT_MAX)
    end_year = forms.IntegerField(label="Төгссөн он", min_value=0, max_value=SMALLINT_MAX)
    edu_level = forms.ModelChoiceField(EducationLevel.objects.all(), label="Боловсрол", required=False)
    profession_type = forms.ModelChoiceField(ProfessionType.objects.all(), label="Мэргэжил", required=False)
    qualification_type = forms.ModelChoiceField(QualificationType.objects.all(), label="Мэргэшил", required=False)
    grade = forms.ModelChoiceField(AcademicDegree.objects.all(), label="Эрдмийн зэрэг", required=False)
    credit_score = forms.DecimalField(
        label="Голч оноо",
        required=False,
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("999.99"),  # wide enough for old rows on another scale; they stay editable
    )
    diplom_number = forms.CharField(label="Диплом/Гэрчилгээ №", max_length=10, required=False, empty_value=None)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # The stored country text travels in the loaded_country hidden field (JSON), bound or unbound.
        raw = self.data.get("loaded_country") if self.is_bound else self.initial.get("loaded_country")
        self.raw_country: str | None = self._free_text_country(raw)

    @staticmethod
    def _free_text_country(raw: Any) -> str | None:
        try:
            text = json.loads(raw) if isinstance(raw, str) else None
        except ValueError:
            return None
        if not isinstance(text, str) or text == "" or _known_country_pk(text) is not None:
            return None
        return text

    @classmethod
    def from_snapshot(cls, snap: dict[str, Any], ext: dict[str, Any]) -> dict[str, Any]:
        initial = super().from_snapshot(snap, ext)
        initial["country"] = _known_country_pk(snap["country"])  # free text stays blank; see raw_country
        return initial

    def values(self) -> tuple[dict[str, Any], dict[str, Any]]:
        columns, ext = super().values()
        picked = self.cleaned_data.get("country")
        columns["country"] = str(picked.pk) if picked is not None else self.raw_country
        return columns, ext

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        start, end = data.get("start_year"), data.get("end_year")
        if start is not None and end is not None and end < start:
            self.add_error("end_year", "Төгссөн он элссэн оноос өмнө байж болохгүй.")
        return data


class CertificateRowForm(PersonalRowForm):
    COLUMNS = (
        ("cert_type", "cert_type_id"),
        ("org_edu", "org_edu"),
        ("profession", "profession"),
        ("spec_profession", "spec_profession"),
        ("certify_number", "certify_number"),
        ("certify_date", "certify_date"),
        ("end_date", "end_date"),
        ("certify_year", "certify_year"),
    )
    LOADED = (
        "employee_id",
        "cert_type_id",
        "org_edu",
        "certify_number",
        "certify_date",
        "profession",
        "end_date",
        "spec_profession",
        "certify_year",
    )
    LISTS = (("cert_type", "spec_edu_type"),)

    cert_type = forms.ModelChoiceField(SpecEduType.objects.all(), label="Тусгай мэргэжлийн төрөл")
    org_edu = forms.CharField(label="Боловсрол олгосон байгууллага", max_length=30)
    profession = forms.CharField(label="Мэргэжил", max_length=20, required=False, empty_value=None)
    spec_profession = forms.CharField(label="Тусгай мэргэжил", max_length=20, required=False, empty_value=None)
    certify_number = forms.CharField(label="Сертификатын дугаар", max_length=20, required=False, empty_value=None)
    certify_date = forms.DateField(label="Сертификат олгосон огноо", required=False)
    end_date = forms.DateField(label="Дууссан огноо", required=False)
    certify_year = forms.IntegerField(label="Төгссөн он", min_value=0, max_value=SMALLINT_MAX)


class TrainingRowForm(PersonalRowForm):
    COLUMNS = (
        ("tr_type", "tr_type"),
        ("description", "description"),
        ("start_date", "start_date"),
        ("start_year", "start_year"),
        ("days", "days"),
        ("amount", "amount"),
        ("pay_type", "pay_type"),
        ("training_center", "training_center"),
    )
    LOADED = (
        "employee_id",
        "tr_type",
        "description",
        "start_date",
        "days",
        "amount",
        "pay_type",
        "training_center",
        "start_year",
    )

    start_year = forms.IntegerField(label="Сургалтын он", min_value=0, max_value=SMALLINT_MAX)
    start_date = forms.DateField(label="Эхэлсэн огноо", required=False)
    training_center = forms.CharField(label="Сургалтын төвийн нэр", max_length=100, required=False, empty_value=None)
    description = forms.CharField(label="Сургалтын төрөл", max_length=50)
    tr_type = forms.TypedChoiceField(label="Хэлбэр", choices=list(TR_TYPES.items()), coerce=int, initial=1)
    days = forms.IntegerField(label="Хоног", min_value=0, max_value=SMALLINT_MAX, required=False)
    amount = MoneyField(label="Төлбөр (₮)", initial=0)
    pay_type = forms.TypedChoiceField(label="Төлсөн хэлбэр", choices=list(PAY_TYPES.items()), coerce=int)

    def values(self) -> tuple[dict[str, Any], dict[str, Any]]:
        columns, ext = super().values()
        columns["amount"] = Decimal(columns["amount"])
        return columns, ext


LEVEL_FIELDS = ("understand_lvl", "speaking_lvl", "reading_lvl", "writing_lvl")


class LanguageRowForm(PersonalRowForm):
    """Level columns hold the level name text. A stored level that is not in the list stays selectable."""

    COLUMNS = (
        ("language", "language_id"),
        ("understand_lvl", "understand_lvl"),
        ("speaking_lvl", "speaking_lvl"),
        ("reading_lvl", "reading_lvl"),
        ("writing_lvl", "writing_lvl"),
        ("description", "description"),
    )
    LOADED = (
        "employee_id",
        "language_id",
        "understand_lvl",
        "speaking_lvl",
        "reading_lvl",
        "writing_lvl",
        "description",
    )
    LISTS = (("language", "language"),)

    language = forms.ModelChoiceField(ForeignLanguage.objects.all(), label="Гадаад хэл")
    understand_lvl = forms.ChoiceField(label="Сонсож ойлгох", required=False)
    speaking_lvl = forms.ChoiceField(label="Ярих", required=False)
    reading_lvl = forms.ChoiceField(label="Унших", required=False)
    writing_lvl = forms.ChoiceField(label="Бичих", required=False)
    description = forms.CharField(label="Тайлбар", max_length=50, required=False, empty_value=None)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        names = [name for name in LanguageLevel.objects.values_list("name", flat=True) if name]
        for field in LEVEL_FIELDS:
            choices: list[tuple[str, str]] = [("", "—")] + [(name, name) for name in names]
            stored = self._stored_level(field)
            if stored is not None and stored not in names:
                choices.append((stored, stored))
            level = cast(forms.ChoiceField, self.fields[field])
            level.choices = choices

    def _stored_level(self, field: str) -> str | None:
        """The level the row had when the form was opened (from the loaded_ hidden field)."""
        raw = self.data.get(f"loaded_{field}") if self.is_bound else self.initial.get(f"loaded_{field}")
        try:
            value = json.loads(raw) if isinstance(raw, str) else None
        except ValueError:
            return None
        return value if isinstance(value, str) and value else None

    def values(self) -> tuple[dict[str, Any], dict[str, Any]]:
        columns, ext = super().values()
        for field in LEVEL_FIELDS:
            columns[field] = columns[field] or None
        return columns, ext

    def empty_lists(self) -> list[tuple[str, str]]:
        out = super().empty_lists()
        if not LanguageLevel.objects.exists():
            out.append(("language_level", "Хэлний түвшин"))
        return out


class TalentRowForm(PersonalRowForm):
    """Keyed by talent_ident: production has no key for emp_talents (one row per employee and talent)."""

    COLUMNS = (("talent", "talent_ident"), ("trained_year", "trained_year"), ("description", "description"))
    LOADED = ("talent_ident", "trained_year", "description")
    LISTS = (("talent", "talent"),)

    talent = forms.ModelChoiceField(TalentKind.objects.all(), label="Авьяас")
    trained_year = forms.IntegerField(label="Сургасан он", min_value=0, max_value=SMALLINT_MAX, required=False)
    description = forms.CharField(label="Тайлбар", max_length=200, required=False, empty_value=None)


class GiftRowForm(PersonalRowForm):
    COLUMNS = (
        ("present_type", "present_type_id"),
        ("pdate", "pdate"),
        ("given_year", "given_year"),
        ("childqty", "childqty"),
        ("child_age", "child_age"),
        ("price", "price"),
        ("given", "given"),
    )
    EXT = ("note",)
    LOADED = ("employee_id", "childqty", "price", "given_year", "pdate", "present_type_id", "child_age", "given")
    LISTS = (("present_type", "present_type"),)

    present_type = forms.ModelChoiceField(PresentType.objects.all(), label="Бэлгийн төрөл")
    pdate = forms.DateField(label="Огноо")
    given_year = forms.IntegerField(label="Бэлэглэсэн он", min_value=0, max_value=INT_MAX)
    childqty = forms.IntegerField(label="Хүүхдийн тоо", min_value=0, max_value=INT_MAX)
    child_age = forms.IntegerField(label="Хүүхдийн нас", min_value=0, max_value=SMALLINT_MAX)
    price = MoneyField(label="Үнэ (₮)", max_digits=14, decimal_places=0)
    given = forms.BooleanField(label="Өгсөн эсэх", required=False)
    note = forms.CharField(label="Тайлбар", max_length=200, required=False)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.adding:
            self.fields["childqty"].initial = 1
            self.fields["given"].initial = True
            # The year defaults to the year of the date, on add only; never changed automatically on edit.
            if self.is_bound and not self.data.get("given_year"):
                try:
                    pdate = forms.DateField().clean(self.data.get("pdate"))
                except forms.ValidationError:
                    pdate = None
                if pdate is not None:
                    # QueryDict -> plain dict of last values (a QueryDict is read-only here).
                    self.data = {key: self.data[key] for key in self.data} | {"given_year": str(pdate.year)}

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        price = data.get("price")
        if price is not None and price != price.to_integral_value():
            self.add_error("price", "Бүхэл төгрөгөөр оруулна уу.")
        return data

    def values(self) -> tuple[dict[str, Any], dict[str, Any]]:
        columns, ext = super().values()
        columns["price"] = int(columns["price"])
        columns["given"] = 1 if columns["given"] else 0
        return columns, ext


class MaterialHelpRowForm(PersonalRowForm):
    COLUMNS = (
        ("material_type", "material_type_id"),
        ("amount", "amount"),
        ("help_date", "help_date"),
        ("description", "description"),
    )
    LOADED = ("employee_id", "amount", "help_date", "material_type_id", "description")
    LISTS = (("material_type", "material_help_type"),)

    material_type = forms.ModelChoiceField(MaterialHelpType.objects.all(), label="Үндэслэл")
    amount = MoneyField(label="Мөнгөний дүн", max_digits=14, decimal_places=2)
    help_date = forms.DateField(label="Огноо")
    description = forms.CharField(label="Тайлбар", max_length=100, required=False, empty_value=None)


class AwardRowForm(PersonalRowForm):
    COLUMNS = (
        ("give_org", "give_org"),
        ("award_name", "award_name"),
        ("award_date", "award_date"),
        ("description", "description"),
    )
    LOADED = ("employee_id", "give_org", "award_name", "award_date", "description")
    LISTS = ()

    give_org = forms.CharField(label="Хаанаас", max_length=40, required=False, empty_value=None)
    award_name = forms.CharField(label="Шагналын нэр", max_length=40)
    award_date = forms.DateField(label="Огноо", required=False)
    # description is NOT NULL in production: an empty box is stored as "" (not NULL).
    description = forms.CharField(label="Тайлбар", max_length=50, required=False, empty_value="")


class DisciplineRowForm(PersonalRowForm):
    COLUMNS = (
        ("from_discipline", "from_discipline"),
        ("discipline_type", "discipline_type_id"),
        ("discipline_date", "discipline_date"),
        ("description", "description"),
        ("discipline_sal_percent", "discipline_sal_percent"),
        ("discipline_enddate", "discipline_enddate"),
    )
    LOADED = (
        "employee_id",
        "from_discipline",
        "discipline_type_id",
        "discipline_date",
        "description",
        "discipline_sal_percent",
        "discipline_enddate",
    )
    LISTS = (("discipline_type", "discipline_type"),)

    from_discipline = forms.CharField(label="Хаанаас", max_length=40, required=False, empty_value=None)
    discipline_type = forms.ModelChoiceField(DisciplineType.objects.all(), label="Шийтгэлийн нэр")
    discipline_date = forms.DateField(label="Огноо")
    description = forms.CharField(label="Тайлбар", max_length=50, required=False, empty_value=None)
    discipline_sal_percent = forms.DecimalField(label="Шийтгэлийн хувь", max_digits=7, decimal_places=2, required=False)
    discipline_enddate = forms.DateField(label="Дуусах огноо", required=False)


class ComplaintRowForm(PersonalRowForm):
    COLUMNS = (
        ("cdate", "cdate"),
        ("ctype", "ctype"),
        ("complaint_name", "complaint_name"),
        ("comment", "comment"),
    )
    LOADED = ("employee_id", "cdate", "ctype", "complaint_name", "comment")
    LISTS = ()

    cdate = forms.DateField(label="Огноо")
    ctype = forms.TypedChoiceField(label="Төрөл", choices=list(COMPLAINT_TYPES.items()), coerce=int, initial=1)
    complaint_name = forms.TypedChoiceField(
        label="Гомдол", choices=list(COMPLAINT_KINDS.items()), coerce=int, initial=1
    )
    comment = forms.CharField(label="Тайлбар", max_length=100, required=False, empty_value=None)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # A stored code outside the two fixed lists stays selectable, so saving the row unchanged still passes.
        for name, labels in (("ctype", COMPLAINT_TYPES), ("complaint_name", COMPLAINT_KINDS)):
            stored = self._stored_code(name)
            field = self.fields[name]
            if isinstance(field, forms.ChoiceField) and stored is not None and stored not in labels:
                field.choices = [*labels.items(), (stored, str(stored))]

    def _stored_code(self, name: str) -> int | None:
        """The code the row had when the form was opened (the loaded snapshot on a post, the initial value on a get)."""
        if self.is_bound:
            raw = self.data.get(f"loaded_{name}")
            try:
                value = json.loads(raw) if raw is not None else None
            except (ValueError, TypeError):
                return None
        else:
            value = self.initial.get(name)
        return value if isinstance(value, int) else None


def _finding(label: str) -> forms.CharField:
    """A medical finding or conclusion: a two-line text box, up to 60 characters, optional."""
    return forms.CharField(
        label=label, max_length=60, required=False, empty_value=None, widget=forms.Textarea(attrs={"rows": 2})
    )


class BodyRowForm(PersonalRowForm):
    COLUMNS = (
        ("inserted_ognoo", "inserted_ognoo"),
        ("term_type", "term_type"),
        ("end_date", "end_date"),
        ("own_letter", "own_letter"),
        ("ear", "ear"),
        ("dotor", "dotor"),
        ("medrel", "medrel"),
        ("setgel_medrel", "setgel_medrel"),
        ("mes_zasal", "mes_zasal"),
        ("nud", "nud"),
        ("female", "female"),
        ("rentgen", "rentgen"),
        ("skin", "skin"),
        ("conclusion", "conclusion"),
        ("sign", "sign"),
    )
    LOADED = (
        "employee_id",
        "inserted_ognoo",
        "term_type",
        "end_date",
        "own_letter",
        "ear",
        "dotor",
        "medrel",
        "setgel_medrel",
        "mes_zasal",
        "nud",
        "female",
        "rentgen",
        "skin",
        "conclusion",
        "sign",
    )
    LISTS = ()

    inserted_ognoo = forms.DateField(label="Үзлэгийн огноо", required=False)
    term_type = forms.CharField(label="Үзлэгийн төрөл", max_length=10, required=False, empty_value=None)
    end_date = forms.DateField(label="Дуусах хугацаа", required=False)
    own_letter = forms.CharField(label="Өөрийн мэдүүлэгээр", max_length=80, required=False, empty_value=None)
    ear = _finding("Чих хамар хоолой")
    dotor = _finding("Дотор")
    medrel = _finding("Мэдрэл")
    setgel_medrel = _finding("Сэтгэл мэдрэл")
    mes_zasal = _finding("Мэс засал")
    nud = _finding("Нүд")
    female = _finding("Эмэгтэйчүүд")
    rentgen = _finding("Рентген")
    skin = _finding("Арьс")
    conclusion = _finding("Дүгнэлт")
    sign = forms.CharField(label="Гарын үсэг", max_length=40, required=False, empty_value=None)


class DriverRowForm(PersonalRowForm):
    COLUMNS = (
        ("driver_type", "driver_type_id"),
        ("number_driver", "number_driver"),
        ("inserted_ognoo", "inserted_ognoo"),
    )
    LOADED = ("employee_id", "driver_type_id", "number_driver", "inserted_ognoo")
    LISTS = (("driver_type", "driver_type"),)

    driver_type = forms.ModelChoiceField(DriverType.objects.all(), label="Жолооны ангилал")
    number_driver = forms.CharField(label="Үнэмлэхний дугаар", max_length=15, required=False, empty_value=None)
    inserted_ognoo = forms.DateField(label="Үнэмлэх авсан огноо", required=False)


class MilitaryRowForm(PersonalRowForm):
    COLUMNS = (
        ("army_rank", "army_rank"),
        ("mil_rank", "mil_rank"),
        ("study_type", "study_type"),
        ("sacking_date", "sacking_date"),
        ("sacking_reason", "sacking_reason"),
    )
    LOADED = ("employee_id", "army_rank", "mil_rank", "study_type", "sacking_date", "sacking_reason")

    army_rank = forms.CharField(label="Цэргийн цол", max_length=20, required=False, empty_value=None)
    mil_rank = forms.CharField(label="Бэлтгэл зэрэг", max_length=20, required=False, empty_value=None)
    study_type = forms.CharField(label="Алба хаасан жил", max_length=20, required=False, empty_value=None)
    sacking_date = forms.DateField(label="Халагдсан огноо", required=False)
    sacking_reason = forms.CharField(label="Халагдсан шалтгаан", max_length=50, required=False, empty_value=None)


class ArmyRankRowForm(PersonalRowForm):
    COLUMNS = (
        ("rank", "rank"),
        ("rank_date", "rank_date"),
        ("addition_r", "addition_r"),
    )
    LOADED = ("employee_id", "rank", "rank_date", "addition_r")
    LISTS = ()

    rank = forms.CharField(label="Цэргийн цол", max_length=20, required=False, empty_value=None)
    rank_date = forms.DateField(label="Цол олгосон огноо", required=False)
    addition_r = forms.DecimalField(label="Нэмэгдлийн хэмжээ", max_digits=14, decimal_places=2, required=False)


class AddressRowForm(PersonalRowForm):
    COLUMNS = (("city", "city_id"), ("district", "district_id"), ("street", "street"))
    LOADED = ("employee_id", "street", "city_id", "district_id")
    LISTS = (("city", "city"),)

    city = forms.ModelChoiceField(City.objects.all(), label="Аймаг, хот")
    # Only the districts of the chosen city are offered (spec §4); the choices follow the city in the modal.
    district = forms.ModelChoiceField(
        District.objects.none(),
        label="Сум, дүүрэг",
        error_messages={"invalid_choice": "Энэ сум, дүүрэг сонгосон аймаг, хотод харьяалагдахгүй."},
    )
    street = forms.CharField(label="Хаяг", max_length=50, required=False, empty_value=None)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        raw = self.data.get(self.add_prefix("city")) if self.is_bound else self.initial.get("city")
        city_pk = getattr(raw, "pk", raw)
        if str(city_pk or "").isdigit():
            self.fields["district"].queryset = District.objects.filter(city_id=int(str(city_pk)))  # type: ignore[attr-defined]

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        city, district = data.get("city"), data.get("district")
        if city is not None and district is not None and district.city_id != city.pk:
            self.add_error("district", "Энэ сум, дүүрэг сонгосон аймаг, хотод харьяалагдахгүй.")
        return data


def _blank(value: Any) -> bool:
    return value is None or value == ""


class HireAddressForm(AddressRowForm):
    """The optional first address on the hire page: all fields may stay empty. Once one is filled,
    city and district are required (the production row needs both)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["city"].required = False
        self.fields["district"].required = False
        # Changing the city re-fetches only the district select (employees:district_options), so it follows the city.
        self.fields["city"].widget.attrs.update(
            {
                "hx-get": reverse("employees:district_options"),
                "hx-trigger": "change",
                "hx-target": "#addr-district-wrap",
                "hx-swap": "outerHTML",
                "hx-include": "this",
            }
        )

    def filled(self) -> bool:
        return any(not _blank(self.cleaned_data.get(name)) for name in ("city", "district", "street"))

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if self.filled():
            if data.get("city") is None and "city" not in self.errors:
                self.add_error("city", "Аймаг, хотыг сонгоно уу.")
            if data.get("district") is None and "district" not in self.errors:
                self.add_error("district", "Сум, дүүрэг сонгоогүй байна.")
        return data


class ContactRowForm(PersonalRowForm):
    COLUMNS = (
        ("contact_type", "contact_type_id"),
        ("name", "name"),
        ("relative", "relative"),
        ("value", "value"),
    )
    LOADED = ("employee_id", "contact_type_id", "name", "relative", "value")
    LISTS = (("contact_type", "contact_type"),)

    contact_type = forms.ModelChoiceField(ContactType.objects.all(), label="Холбоо барих төрөл")
    name = forms.CharField(label="Нэр", max_length=100)
    relative = forms.CharField(label="Хамаарал", max_length=10)
    value = forms.CharField(label="Утас, имэйл", max_length=30, required=False, empty_value=None)


class HireContactForm(ContactRowForm):
    """The optional emergency contact on the hire page: all fields may stay empty. Once one is filled,
    type, name and relation are required."""

    REQUIRED_WHEN_FILLED = ("contact_type", "name", "relative")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for name in self.REQUIRED_WHEN_FILLED:
            self.fields[name].required = False

    def filled(self) -> bool:
        return any(not _blank(self.cleaned_data.get(name)) for name in (*self.REQUIRED_WHEN_FILLED, "value"))

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if self.filled():
            for name in self.REQUIRED_WHEN_FILLED:
                if _blank(data.get(name)) and name not in self.errors:
                    self.add_error(name, "Заавал бөглөнө үү.")
        return data


FORMS: dict[str, type[PersonalRowForm]] = {
    "family": FamilyRowForm,
    "relative": RelativeRowForm,
    "education": EducationRowForm,
    "before_work": BeforeWorkRowForm,
    "certificate": CertificateRowForm,
    "training": TrainingRowForm,
    "language": LanguageRowForm,
    "talent": TalentRowForm,
    "skill": SkillWorkRowForm,
    "gift": GiftRowForm,
    "material_help": MaterialHelpRowForm,
    "award": AwardRowForm,
    "discipline": DisciplineRowForm,
    "complaint": ComplaintRowForm,
    "body": BodyRowForm,
    "driver": DriverRowForm,
    "military": MilitaryRowForm,
    "army_rank": ArmyRankRowForm,
    "address": AddressRowForm,
    "contact": ContactRowForm,
}


KIND_CHOICES = [(MAIN, slots.KIND_LABELS[MAIN]), (TEMPORARY, slots.KIND_LABELS[TEMPORARY])]


class SlotForm(StyledForm):
    position = forms.ModelChoiceField(Position.objects.order_by("name"), label="Албан тушаал")
    branch = forms.ModelChoiceField(Branch.objects.order_by("name"), label="Салбар")
    kind = forms.ChoiceField(choices=KIND_CHOICES, label="Төрөл")
    year = forms.IntegerField(label="Он", min_value=MIN_YEAR, max_value=MAX_YEAR)
    qty = forms.IntegerField(label="Орон тоо", min_value=0, max_value=100000)

    def __init__(self, *args: Any, row: NazgRow | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.row = row

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if self.errors:
            return data
        key = {k: data[k] for k in ("position", "branch", "kind", "year")}
        holder = NazgRow.objects.filter(**key).first()
        if holder is not None and (self.row is None or holder.pk != self.row.pk):
            self.add_error(None, _exists_message(holder))
        return data
