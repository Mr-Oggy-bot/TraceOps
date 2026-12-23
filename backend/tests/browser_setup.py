"""Second real synthetic publication for browser selection, after m5_checks.

Use a fresh pytest process with the background worker stopped. The module-scoped
fixtures create new paired runs. Never copy a benchmark or change a stored result.
"""
from app.evaluations.store import publish
from tests.m3_checks import client, reset_window, scope
from tests.m5_checks import evaluator, publication


def test_browser_can_select_two_distinct_synthetic_publications(publication, evaluator):
    result = publish(publication)
    assert not result["replayed"]
    response = evaluator.get("/api/v1/evaluations")
    assert response.status_code == 200
    choices = {
        item["id"] for item in response.json()["items"]
        if item["manifest"]["code_version"] == "synthetic-contract-test-not-benchmark"
    }
    assert publication["id"] in choices
    assert len(choices) >= 2, "Run m5_checks before the browser setup"
