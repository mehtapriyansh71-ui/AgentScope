from app.database.seed import DEFAULT_CRITERIA
from app.services.evaluation_service import _assess_fact, compute_weighted_score


def test_weighted_score_all_criteria_applicable():
    scores = {
        "correctness": 100.0,
        "relevance": 80.0,
        "task_completion": 100.0,
        "tool_usage": 50.0,
        "response_quality": 90.0,
    }
    overall, applicable, weight_sum = compute_weighted_score(scores, DEFAULT_CRITERIA)
    assert weight_sum == 100.0
    assert overall == 90.0
    assert all(c["applicable"] for c in applicable)


def test_weighted_score_na_tool_usage_renormalisation():
    scores = {
        "correctness": 90.0,
        "relevance": 90.0,
        "task_completion": 90.0,
        "tool_usage": None,  # N/A
        "response_quality": 90.0,
    }
    overall, applicable, weight_sum = compute_weighted_score(scores, DEFAULT_CRITERIA)
    assert weight_sum == 90.0
    assert overall == 90.0
    tool_entry = next(c for c in applicable if c["key"] == "tool_usage")
    assert tool_entry["applicable"] is False
    assert tool_entry["effective_weight_pct"] is None
    correctness_entry = next(c for c in applicable if c["key"] == "correctness")
    assert correctness_entry["effective_weight_pct"] == round((40 / 90) * 100, 2)


def test_fact_matching_normalises_currency_and_casing():
    output = "Subtotal is $1,000.00. After 15% discount, final total is $918.00 within 30 days."
    assert _assess_fact(output, "1000") == "matched"
    assert _assess_fact(output, "918") == "matched"
    assert _assess_fact(output, "30 DAYS") == "matched"
    assert _assess_fact(output, "restocking fee") == "missing"
