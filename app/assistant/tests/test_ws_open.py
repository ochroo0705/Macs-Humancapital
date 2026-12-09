"""«Хүснэгт болгон нээх»: a tab opened from a saved SQL answer starts with the answer's column labels.

The Django ws_open view and the answer card's button are retired (P5); the React workspace calls the API. What is left
here is the service that opens the tab. No Firebird: the gate's switch and database seams are monkeypatched on
assistant.sqlanswer, the catalogue seam is assistant.ws_gate.catalogue_views, and the checker's catalogue is
assistant.ws_service.catalogue_for.
"""

from collections.abc import Iterator

import pytest
from django.core.cache import cache
from sqlcore.catalogue import Catalogue, Column, View

from assistant import sqlanswer, ws_gate, ws_service
from assistant.models import HelpQuestion, Outcome
from assistant.tests.test_sql_tool import QUESTION

EMPLOYEES = View(
    name="GOV_EMPLOYEES",
    description="Employees you may see",
    columns=(Column("ID", "employee id"), Column("NAME", "full name")),
)
CATALOGUE = Catalogue(views=(EMPLOYEES,))
SQL = "SELECT ID, NAME FROM GOV_EMPLOYEES"


@pytest.fixture(autouse=True)
def _clear_gate_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _seams(monkeypatch: pytest.MonkeyPatch) -> None:
    """The gate starts closed (switch off); the checker sees one view, so the stored SQL passes check_sql."""
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: False)
    monkeypatch.setattr(sqlanswer, "_database_ready", lambda: True)
    monkeypatch.setattr(ws_gate, "catalogue_views", lambda user: (EMPLOYEES,))
    monkeypatch.setattr(ws_service, "catalogue_for", lambda user: CATALOGUE)


def open_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sqlanswer, "_setting_enabled", lambda: True)
    cache.clear()


def test_tab_opened_from_an_answer_starts_with_the_models_labels(
    db: None, role_user, monkeypatch: pytest.MonkeyPatch
) -> None:
    from assistant.models import WorkspaceVersion
    from assistant.ws_service import open_from_question

    user = role_user("hr")
    open_gate(monkeypatch)
    question = HelpQuestion.objects.create(
        user=user, question=QUESTION, outcome=Outcome.SQL, sql=SQL, sql_labels='{"N": "Тоо"}'
    )
    tab = open_from_question(user, question)
    assert WorkspaceVersion.objects.get(tab=tab).labels == '{"N": "Тоо"}'
