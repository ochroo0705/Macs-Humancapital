from django.urls import path

from autoservice import (
    repairs,
    views,
    views_bookings,
    views_cards,
    views_diagnosis,
    views_dirs,
    views_discounts,
    views_promotions,
    views_quotes,
    views_repairs,
    views_settings,
    views_teller,
    views_vehicles,
)

app_name = "autoservice"


def _shop(prefix: str, kind: int, tag: str) -> list:  # type: ignore[type-arg]
    """The repair routes of one shop: aggregate (`repairs/...`) or body (`body-repairs/...`)."""
    k = {"kind": kind}
    return [
        path(f"{prefix}", views_repairs.repair_list, k, name=tag),
        path(f"{prefix}/journal", views_repairs.repair_journal, k, name=f"{tag}-journal"),
        path(f"{prefix}/<int:pk>", views_repairs.repair_detail, k, name=f"{tag}-detail"),
        path(f"{prefix}/<int:pk>/start", views_repairs.repair_start, k, name=f"{tag}-start"),
        path(f"{prefix}/<int:pk>/finish", views_repairs.repair_finish, k, name=f"{tag}-finish"),
        path(f"{prefix}/<int:pk>/undo", views_repairs.repair_undo, k, name=f"{tag}-undo"),
        path(f"{prefix}/<int:pk>/discount-card", views_repairs.repair_discount_card, k, name=f"{tag}-discount-card"),
        path(f"{prefix}/<int:pk>/payments", views_repairs.repair_pay, k, name=f"{tag}-pay"),
        path(f"{prefix}/<int:pk>/payments/<int:journal_id>", views_repairs.repair_payment, k, name=f"{tag}-payment"),
        path(f"{prefix}/<int:pk>/act", views_repairs.repair_act, k, name=f"{tag}-act"),
        path(f"{prefix}/<int:pk>/act/template", views_repairs.repair_act_template, k, name=f"{tag}-act-template"),
        path(f"{prefix}/<int:pk>/act/accept", views_repairs.repair_act_accept, k, name=f"{tag}-act-accept"),
    ]


urlpatterns = [
    path("login", views.login, name="login"),
    path("logout", views.logout, name="logout"),
    path("me", views.me, name="me"),
    path("dirs", views.directory_index, name="directories"),
    path("dirs/<slug:slug>", views.directory, name="directory"),
    path("dirs/<slug:slug>/<int:pk>", views_dirs.directory_item, name="directory-item"),
    path("quotes", views_quotes.quote_list, name="quotes"),
    path("quotes/<int:pk>", views_quotes.quote_detail, name="quote"),
    *_shop("repairs", repairs.AGGREGATE, "repairs"),
    path("repairs/<int:pk>/promotions", views_repairs.repair_promotions, name="repairs-promotions"),
    *_shop("body-repairs", repairs.BODY, "body-repairs"),
    path("payment-methods", views_repairs.payment_methods, name="payment-methods"),
    path("price-lists", views_repairs.price_lists, name="price-lists"),
    path("discount-cards", views_cards.card_list, name="discount-cards"),
    path("vehicles", views_vehicles.vehicle_list, name="vehicles"),
    path("vehicles/hur", views_vehicles.vehicle_hur, name="vehicle-hur"),
    path("vehicles/<int:pk>", views_vehicles.vehicle_detail, name="vehicle"),
    path("promotions", views_promotions.promotion_list, name="promotions"),
    path("promotions/<int:pk>", views_promotions.promotion_detail, name="promotion"),
    path("discount-card-configs", views_cards.card_configs, name="discount-card-configs"),
    path("discount-cards/intervals", views_cards.card_intervals, name="discount-card-intervals"),
    path("discount-cards/<int:pk>", views_cards.card_detail, name="discount-card"),
    path("discount-cards/<int:pk>/statement", views_cards.card_statement, name="discount-card-statement"),
    path("discounts", views_discounts.discount_list, name="discounts"),
    path("discounts/lookups", views_discounts.discount_lookups, name="discount-lookups"),
    path("discounts/items", views_discounts.discount_items, name="discount-items"),
    path("discounts/<int:pk>", views_discounts.discount_detail, name="discount"),
    path("settings", views_settings.settings_main, name="settings"),
    path("settings/advanced/unlock", views_settings.advanced_unlock, name="settings-advanced-unlock"),
    path("settings/advanced", views_settings.settings_advanced, name="settings-advanced"),
    path("bookings", views_bookings.booking_list, name="bookings"),
    path("bookings/branches", views_bookings.branch_list, name="booking-branches"),
    path("bookings/employees", views_bookings.employee_list, name="booking-employees"),
    path("bookings/settings/<int:branch>", views_bookings.branch_settings, name="booking-settings"),
    path("bookings/services", views_bookings.service_list, name="booking-services"),
    path("bookings/services/<int:pk>", views_bookings.service_item, name="booking-service"),
    path("bookings/slots", views_bookings.slot_list, name="booking-slots"),
    path("bookings/<int:pk>", views_bookings.booking_item, name="booking"),
    path("diag/templates", views_diagnosis.template_list, name="diag-templates"),
    path("diag/templates/<int:pk>", views_diagnosis.template_item, name="diag-template"),
    path("diag/templates/<int:pk>/duplicate", views_diagnosis.template_duplicate, name="diag-template-duplicate"),
    path("diag/reports", views_diagnosis.report_list, name="diag-reports"),
    path("diag/reports/<int:pk>", views_diagnosis.report_item, name="diag-report"),
    path("diag/reports/<int:pk>/finish", views_diagnosis.report_finish, name="diag-report-finish"),
    path("teller/codes", views_teller.code_list, name="teller-codes"),
    path("teller/codes/<str:user_name>", views_teller.code_item, name="teller-code"),
]
