"""The company settings form and the section table of the company settings page. Moved out of employees/admin.py
so the React admin service can use the form without importing Unfold. The Django admin imports these names back."""

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from accounts import modules
from django import forms
from django.core.exceptions import FieldDoesNotExist
from django.core.files.uploadedfile import UploadedFile
from django.forms import modelform_factory
from PIL import Image

from .models import CompanySettings, Employee, EmployeeExt
from .self_edit import ELIGIBLE
from .services import order_docs


def _module_field(module: modules.Module) -> forms.BooleanField:
    help_text = module.description + " Унтраахад алга болох: " + "; ".join(module.effects) + "."
    return forms.BooleanField(label=module.label, required=False, help_text=help_text)


MODULE_FIELDS = {f"module_{m.key}": _module_field(m) for m in modules.MODULES}


# Limits of the three number boxes. The clean methods below enforce them; the admin panel (adminpanel/company.py)
# shows them as min and max, so both read these tuples.
SOON_DAYS_RANGE = (1, 365)
SELFFORM_RETENTION_DAYS_RANGE = (1, 3650)
SELFFORM_DEFAULT_HOURS_RANGE = (1, 8760)


LETTERHEAD_MAX_BYTES = 2 * 1024 * 1024
LETTERHEAD_FORMATS = ("PNG", "JPEG")
LETTERHEAD_MAX_LINES = 8  # the letterhead must fit the top of the page (see order_docs.LETTERHEAD_MAX_SHARE)
LETTERHEAD_MAX_CHARS = 120  # per line


LETTERHEAD_LABELS = {
    "letterhead_logo": "Лого",
    "letterhead_lines": "Хаяг, утасны мөрүүд",
    "letterhead_rule": "Доор нь шугам татах",
}

# The birth-place fields are form-only (EmployeeForm), so their labels are not on a model.
BIRTH_PLACE_LABELS = {
    "birth_city": "Төрсөн аймаг, хот",
    "birth_district": "Төрсөн сум, дүүрэг",
    "birth_place_text": "Төрсөн газар",
}


def approval_field_label(name: str) -> str:
    """The Mongolian label of an eligible personal field: the model's verbose name, the form label for the birth place
    fields, and the raw name only when neither exists."""
    if name in BIRTH_PLACE_LABELS:
        return BIRTH_PLACE_LABELS[name]
    for model in (Employee, EmployeeExt):
        try:
            return str(model._meta.get_field(name).verbose_name)
        except FieldDoesNotExist:
            continue
    return name


class CompanySettingsForm(forms.ModelForm):  # type: ignore[type-arg]
    """The limits and help of the self-form settings. They live in the form, not on the model fields, so the
    migrations do not change. The module switches are form-only checkboxes (module_<key>); the admin saves them
    through accounts.modules.set_state."""

    vars().update(MODULE_FIELDS)  # declared fields: one checkbox per module in accounts.modules.MODULES

    # Own-info edit: which eligible personal fields wait for an HR approval. Only ELIGIBLE names can be chosen.
    self_edit_approval_fields = forms.MultipleChoiceField(
        label="Баталгаажуулалт шаардах талбарууд",
        required=False,
        choices=[(name, approval_field_label(name)) for name in sorted(ELIGIBLE)],
        widget=forms.CheckboxSelectMultiple,
        help_text="Сонгосон талбарыг ажилтан засахад HR батлах хүсэлт болно. Сонгоогүй талбар шууд хадгалагдана.",
    )

    class Meta:
        model = CompanySettings
        fields = [
            "soon_days",
            "governed_sql_enabled",
            "report_corrections",
            "selfform_base_url",
            "selfform_notice",
            "selfform_retention_days",
            "selfform_default_hours",
            "self_edit_approval_fields",
            "letterhead_logo",
            "letterhead_lines",
            "letterhead_logo_place",
            "letterhead_text_align",
            "letterhead_logo_size",
            "letterhead_rule",
            "letterhead_every_page",
        ]
        help_texts = {
            "selfform_base_url": (
                "Ажилтанд илгээх холбоосын эхлэл хэсэг, жишээ нь https://hr.example.mn. "
                "Хоосон бол маягтыг үүсгэж буй хөтчийн хаягийг ашиглана."
            ),
            "selfform_retention_days": (
                "Ажилтны хувийн мэдээлэл (хариулт, зураг) баталгаажуулсан, татгалзсан, цуцалсан эсвэл "
                "хугацаа дууссанаас хойш энэ хоногийн дараа автоматаар устгана. Нэр, огноо, үр дүн хадгалагдана. "
                "1-3650 хоног."
            ),
            "selfform_default_hours": ("Холбоос үүсгэхэд анхдагчаар хүчинтэй байх цаг. 1-8760 цаг (нэг жил) хооронд."),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        current = modules.state()
        for module in modules.MODULES:
            self.fields[f"module_{module.key}"].initial = current[module.key]
        # Plain labels for the top-of-page block (the model's names use the loanword «бланк»; changing them would need migrations).
        for name, label in LETTERHEAD_LABELS.items():
            self.fields[name].label = label
        notice = self.fields["selfform_notice"]
        notice.help_text = (
            "Ажилтан маягт илгээхдээ хүлээн зөвшөөрөх мэдэгдэл. {company} гэж бичвэл байгууллагын нэр, "
            "{days} гэж бичвэл хадгалах хоног орно."
        )
        if not self.instance.selfform_notice.strip():
            notice.help_text += (
                " Одоо хоосон тул загвар текст ашиглагдана. Энэ загварын үгийг байгууллага хэрэглэхээс өмнө "
                "өөрөө уншиж, хууль зүйн хувьд баталгаажуулсан байх ёстой."
            )

    def clean_self_edit_approval_fields(self) -> list[str]:
        names: list[str] = sorted(set(self.cleaned_data.get("self_edit_approval_fields") or []))
        return names

    def clean_soon_days(self) -> int:
        days: int = self.cleaned_data["soon_days"]
        low, high = SOON_DAYS_RANGE
        if not low <= days <= high:
            raise forms.ValidationError("«Дөхсөн» гэж тооцох хоног 1-365 хоногийн хооронд байх ёстой.")
        return days

    def clean_selfform_default_hours(self) -> int:
        hours: int = self.cleaned_data["selfform_default_hours"]
        low, high = SELFFORM_DEFAULT_HOURS_RANGE
        if not low <= hours <= high:
            raise forms.ValidationError("Холбоосын хугацаа 1-8760 цагийн хооронд байх ёстой.")
        return hours

    def clean_selfform_retention_days(self) -> int:
        days: int = self.cleaned_data["selfform_retention_days"]
        low, high = SELFFORM_RETENTION_DAYS_RANGE
        if not low <= days <= high:
            raise forms.ValidationError("Хадгалах хугацаа 1-3650 хоногийн хооронд байх ёстой.")
        return days

    def clean_selfform_base_url(self) -> str:
        url: str = self.cleaned_data["selfform_base_url"].strip()
        if not url:
            return url
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise forms.ValidationError("Хаяг http:// эсвэл https:// -ээр эхэлсэн, домэйнтэй байх ёстой.")
        if len(url) > 200:
            raise forms.ValidationError("Хаяг 200 тэмдэгтээс хэтрэхгүй байх ёстой.")
        return url

    def clean_letterhead_lines(self) -> str:
        """At most LETTERHEAD_MAX_LINES non-empty lines of at most LETTERHEAD_MAX_CHARS characters: a longer letterhead
        would not fit the top of the order's page. Blank lines do not count."""
        text: str = self.cleaned_data.get("letterhead_lines") or ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > LETTERHEAD_MAX_LINES:
            raise forms.ValidationError(f"Хаяг, утасны текст {LETTERHEAD_MAX_LINES} мөрөөс хэтрэхгүй байх ёстой.")
        if any(len(line) > LETTERHEAD_MAX_CHARS for line in lines):
            raise forms.ValidationError(f"Хаяг, утасны мөр {LETTERHEAD_MAX_CHARS} тэмдэгтээс хэтрэхгүй байх ёстой.")
        return text

    def clean_letterhead_logo(self) -> Any:
        """Only a newly uploaded file is checked; a logo already stored (or a cleared one) passes unchanged."""
        upload = self.cleaned_data.get("letterhead_logo")
        if not isinstance(upload, UploadedFile):
            return upload
        if (upload.size or 0) > LETTERHEAD_MAX_BYTES:
            raise forms.ValidationError("Лого 2 МБ-аас ихгүй байх ёстой.")
        try:
            with Image.open(upload) as image:
                fmt = image.format
                pixels = image.width * image.height  # known from the header, before the picture is decoded
                image.verify()
        except Exception:  # Pillow raises several error types for a broken or truncated picture
            raise forms.ValidationError("Лого зургийг уншиж чадсангүй. PNG эсвэл JPG файл оруулна уу.") from None
        finally:
            upload.seek(0)
        if fmt not in LETTERHEAD_FORMATS:
            raise forms.ValidationError("Лого зөвхөн PNG эсвэл JPG форматтай байх ёстой.")
        if pixels > order_docs.LETTERHEAD_MAX_PIXELS:
            raise forms.ValidationError("Лого зургийн хэмжээ 25 мегапикселээс хэтрэхгүй байх ёстой.")
        return upload


@dataclass(frozen=True)
class Section:
    """One block of the company settings page: its heading, its optional intro text and its fields in order."""

    key: str
    title: str | None
    description: str
    fields: tuple[str, ...]


SECTIONS: tuple[Section, ...] = (
    Section("main", None, "", ("name", "director_name")),
    Section(
        "letterhead",
        "Тушаалын дээд хэсэг (лого, хаяг)",
        "Тушаалыг PDF-ээр хэвлэхэд хуудасны дээд талд гарах лого, байгууллагын хаяг, утас. "
        "Word загварт оруулах шаардлагагүй: PDF хэвлэхэд өөрөө нэмэгдэнэ.",
        (
            "letterhead_logo",
            "letterhead_lines",
            "letterhead_logo_place",
            "letterhead_text_align",
            "letterhead_logo_size",
            "letterhead_rule",
            "letterhead_every_page",
        ),
    ),
    Section(
        "orders",
        "Тушаал шаардах өөрчлөлтүүд",
        "Сонгоогүй төрлийн өөрчлөлтийг тушаалгүйгээр хадгалж, хүчинтэй өдрөөс нь мөрдөнө "
        "(тушаалыг цаасаар хөтөлнө). Өмнө гарсан тушаал, гарын үсэг хүлээж буй өөрчлөлт хэвээр үлдэнэ.",
        tuple(CompanySettings.ORDER_FLAGS.values()),
    ),
    Section("slots", "Орон тооны хязгаар", "", ("enforce_position_slots",)),
    Section("contracts", "Гэрээ, туршилтын хугацаа", "", ("soon_days",)),
    Section("sql", "Туслахын өгөгдлийн хариулт", "", ("governed_sql_enabled",)),
    Section("reports", "Тайлан", "", ("report_corrections",)),
    Section(
        "own_info",
        "Өөрийн мэдээлэл",
        "Ажилтан өөрийн хувийн мэдээллээ өөрөө засах боломжтой. Энд сонгосон талбарыг засахад HR-ийн "
        "батлах хүсэлт үүснэ; сонгоогүй талбар шууд хадгалагдана. "
        "Зөвхөн жагсаалтад байгаа талбар сонгогдоно.",
        ("self_edit_approval_fields",),
    ),
    Section(
        "modules",
        "Модулиуд",
        "Байгууллагадаа хэрэггүй хэсгийг унтрааж болно. Унтраахад цэс, хайлт, туслах, хуудаснаас алга "
        "болно. Өгөгдөл устахгүй: дахин асаахад бүгд эргэж гарна.",
        tuple(MODULE_FIELDS),
    ),
    Section(
        "selfform",
        "Өөрөө бөглөх анкет",
        "Ажилтан өөрөө маягтаа бөглөх холбоосын тохиргоо. Хувийн мэдээллийг хадгалах хугацаа "
        "энд тохируулагдана; хугацаа өнгөрөхөд хариулт, зургийг автоматаар устгана.",
        (
            "selfform_base_url",
            "selfform_notice",
            "selfform_retention_days",
            "selfform_default_hours",
        ),
    ),
)

ALL_FIELDS: tuple[str, ...] = tuple(field for section in SECTIONS for field in section.fields)


def class_for_panel() -> type[CompanySettingsForm]:
    """The form class the React admin uses: every field of the page. The module checkboxes are declared on the form
    and need no listing."""
    names = [name for name in ALL_FIELDS if name not in MODULE_FIELDS]
    form_class: type[CompanySettingsForm] = modelform_factory(CompanySettings, form=CompanySettingsForm, fields=names)
    return form_class
