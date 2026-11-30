"""Which of their own personal details an employee may change on their own page (spec: own-info-edit).

Three tiers: "direct" (saved at once), "approval" (sent to HR to approve) and "never" (HR only). The defaults below
are the spec's; the approval list can move a field between direct and approval, but only inside ELIGIBLE."""

DIRECT_DEFAULT: frozenset[str] = frozenset(
    {
        "private_phone",
        "phone2",
        "birth_city",
        "birth_district",
        "birth_place_text",
        "education_level",
        "academic_degree",
        "blood_type",
        "blood_rh",
        "military_service",
        "social_origin",
        "housing_condition",
        "living_standard",
        "car_ownership",
        "clothing_size",
        "shoe_size",
        "elected_position",
    }
)

APPROVAL_DEFAULT: frozenset[str] = frozenset(
    {
        "register_no",
        "birth_date",
        "gender",
        "clan_name",
        "citizenship",
        "foreign_emp",
        "passport_no",
        "marital_status",
    }
)

DIRECT_KINDS: frozenset[str] = frozenset(
    {
        "address",
        "contact",
        "family",
        "relative",
        "education",
        "before_work",
        "certificate",
        "training",
        "language",
        "talent",
    }
)

ELIGIBLE: frozenset[str] = DIRECT_DEFAULT | APPROVAL_DEFAULT


def field_tier(name: str, approval: frozenset[str]) -> str:
    """The tier of one field: "approval" when it is eligible and listed in `approval`, "direct" when it is eligible
    and not listed, "never" for anything outside ELIGIBLE."""
    if name not in ELIGIBLE:
        return "never"
    return "approval" if name in approval else "direct"


def kind_tier(kind: str) -> str:
    """The tier of one related-record kind (address, family, ...): "direct" or "never"."""
    return "direct" if kind in DIRECT_KINDS else "never"


def approval_fields() -> frozenset[str]:
    """The fields that need an HR approval: the admin's list (CompanySettings.self_edit_approval_fields), never more
    than ELIGIBLE. The import is inside the function because employees.models imports this module."""
    from employees.models import CompanySettings

    return frozenset(CompanySettings.get().self_edit_approval_fields) & ELIGIBLE
