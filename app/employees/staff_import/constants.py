"""The fixed texts of the staff Excel import screens: the rejected-rows file name, the refusals shown after a
preview or run, and the status labels. Plain values, no request: the views and the API both read them."""

from employees.staff_import.service import IN_PROGRESS

REJECTED_NAME = "алдаатай-мөрүүд.xlsx"

PREVIEW_ERRORS = {
    "count": "Ажилтны тоо таарахгүй байна. Импорт хийгдсэнгүй. Тоог дахин бичнэ үү.",
    "none": "Импорт хийх шинэ ажилтан алга.",
    "claimed": "Энэ файлыг аль хэдийн импортолж байна эсвэл импортолсон байна.",
    "file": "Файлыг уншиж чадсангүй. Файлыг дахин оруулна уу.",
    "busy": IN_PROGRESS,
}

STATUS_LOOK = {
    "new": ("Шинэ", "bg-emerald-100 text-emerald-800"),
    "duplicate": ("Давхардсан", "bg-amber-100 text-amber-900"),
    "error": ("Алдаатай", "bg-red-50 text-red-700 ring-1 ring-inset ring-red-200"),
}
