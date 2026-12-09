"""The desktop's rights rules (rights.py), on the RGHT_SERV values found in a real MACS database."""

from autoservice import repairs, rights

AGG, BODY = repairs.AGGREGATE, repairs.BODY


def test_kind_numbers_match_the_repairs_module() -> None:
    assert (AGG, BODY) == (1, 2)


def test_a_right_is_a_substring_of_the_string() -> None:
    assert rights.has("allain1kin", "all") and rights.has("allain1kin", "ai")
    assert rights.has("allain1kin", "n1") and rights.has("allain1kin", "ki")
    assert not rights.has("allain1kin", "n2") and not rights.has("allain1kin", "j")
    assert not rights.has("anything", "")
    assert not rights.has("", "g")


def test_sysdba_gets_the_fixed_set_whatever_its_row_says() -> None:
    assert rights.effective("sysdba", "") == "gn1n2tmall"
    assert rights.effective(" SYSDBA ", "j") == "gn1n2tmall"
    assert rights.effective("dash", "  n1tm ") == "n1tm"
    assert rights.effective("dash", None) == ""


def test_sysdba_can_do_everything() -> None:
    p = rights.permissions(rights.effective("SYSDBA", ""))
    assert p["use_app"] and p["pay"] and p["undo"] and p["admin"] and p["teller"]
    assert p["aggregate"] == {"view": True, "edit_any": True, "edit_own": False, "garage": True}
    assert p["body"] == {"view": True, "edit_any": True, "edit_own": False, "garage": True}
    assert rights.can_edit_card("gn1n2tmall", AGG, "OTHER", "SYSDBA")


def test_no_service_right_cannot_use_the_program() -> None:
    p = rights.permissions("")
    assert not p["use_app"] and not p["aggregate"]["view"] and not p["body"]["view"] and not p["pay"]


def test_engineer_edits_only_own_cards_and_cannot_take_payments() -> None:
    r = "ai"
    assert rights.can_edit_card(r, AGG, "dash", "DASH")
    assert rights.can_edit_card(r, AGG, None, "dash")  # a new card is the user's own
    assert not rights.can_edit_card(r, AGG, "uugan", "dash")
    assert not rights.can_edit_card(r, AGG, "", "dash")
    # the payment window needs g, n1, n2, j or all besides the card's edit right
    assert not rights.can_pay(r, AGG, "dash", "dash")


def test_accountant_edits_any_card_and_takes_payments() -> None:
    r = "n1tm"
    assert rights.can_edit_card(r, AGG, "uugan", "dash")
    assert rights.can_pay(r, AGG, "uugan", "dash")
    p = rights.permissions(r)
    assert p["teller"] and p["card_discount"] and p["expense_account"] and not p["undo"]


def test_boss_only_reads() -> None:
    p = rights.permissions("j")
    assert p["use_app"] and p["aggregate"]["view"] and p["body"]["view"] and p["pay"]
    assert not rights.can_edit_card("j", AGG, None, "dash")
    assert not rights.can_edit_card("j", BODY, "dash", "dash")
    assert not rights.can_pay("j", AGG, "dash", "dash")


def test_general_and_all_alone_do_not_edit_cards_as_on_the_desktop() -> None:
    for r in ("g", "all"):
        assert rights.permissions(r)["aggregate"]["view"]
        assert not rights.can_edit_card(r, AGG, None, "dash")


def test_body_cards_accept_either_pair_of_codes() -> None:
    assert rights.can_edit_card("n2", BODY, "uugan", "dash")
    assert rights.can_edit_card("n1", BODY, "uugan", "dash")  # what the desktop's body unit actually checks
    assert rights.can_edit_card("ki", BODY, "dash", "dash")
    assert not rights.can_edit_card("ki", BODY, "uugan", "dash")
    assert not rights.can_edit_card("n2", AGG, "uugan", "dash")  # n2 is not an aggregate right
    assert not rights.permissions("ki")["aggregate"]["view"]
    assert rights.permissions("ki")["body"]["view"]


def test_payment_lines_of_others_need_all() -> None:
    assert rights.can_change_payment("n1", "DASH", "dash")
    assert not rights.can_change_payment("n1", "UUGAN", "dash")
    assert not rights.can_change_payment("n1", None, "dash")
    assert rights.can_change_payment("tmallain1kin", "UUGAN", "dash")


def test_real_rights_strings() -> None:
    p = rights.permissions("allain1kin")
    assert p["undo"] and p["admin"] and p["aggregate"]["edit_any"] and p["body"]["edit_any"]
    p = rights.permissions("n1tmn2")
    assert p["body"]["view"] and p["body"]["edit_any"] and not p["undo"]
