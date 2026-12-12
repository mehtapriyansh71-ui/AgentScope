import re
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import AgentRun, Evaluation, EvaluationProfile, EvaluationTestCase, TraceStep
from app.schemas.evaluations import ManualEvaluationRequest


def _normalize_text(text: str) -> str:
    lowered = text.lower()
    # Remove commas inside numbers (e.g. $1,000.00 -> $1000.00)
    lowered = re.sub(r"(?<=\d),(?=\d)", "", lowered)
    # Normalize punctuation to spaces while keeping decimals intact
    cleaned = re.sub(r"[^\w\s.]", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _fact_present(normalized_output: str, raw_output_lower: str, fact: str) -> bool:
    norm_fact = _normalize_text(fact)
    if not norm_fact:
        return True
    if norm_fact in normalized_output or fact.lower().strip() in raw_output_lower:
        return True
    # Also handle numeric fact tokens like "1000" matching "1000.00"
    if re.fullmatch(r"\d+", norm_fact):
        if re.search(rf"\b{re.escape(norm_fact)}(?:\.0+)?\b", normalized_output):
            return True
    return False


def compute_weighted_score(
    scores: dict[str, Optional[float]],
    criteria: list[dict[str, Any]],
) -> tuple[Optional[float], list[dict[str, Any]], float]:
    """
    Compute weighted score with N/A criterion exclusion and weight renormalisation.
    Returns (overall_score, applicable_criteria_list, effective_weight_sum).
    """
    applicable: list[dict[str, Any]] = []
    weighted_sum = 0.0
    weight_sum = 0.0

    for item in criteria:
        key = item["key"]
        weight = float(item["weight"])
        score = scores.get(key)
        if score is None:
            applicable.append(
                {
                    "key": key,
                    "name": item["name"],
                    "weight": weight,
                    "effective_weight_pct": None,
                    "score": None,
                    "applicable": False,
                    "heuristic": bool(item.get("heuristic", False)),
                }
            )
            continue
        weight_sum += weight
        weighted_sum += float(score) * weight
        applicable.append(
            {
                "key": key,
                "name": item["name"],
                "weight": weight,
                "score": round(float(score), 2),
                "applicable": True,
                "heuristic": bool(item.get("heuristic", False)),
            }
        )

    if weight_sum <= 0:
        return None, applicable, 0.0

    for item in applicable:
        if item["applicable"]:
            item["effective_weight_pct"] = round((item["weight"] / weight_sum) * 100.0, 2)

    overall = round(weighted_sum / weight_sum, 2)
    return overall, applicable, round(weight_sum, 2)


def _get_profile_for_run(db: Session, run: AgentRun) -> EvaluationProfile:
    if run.agent and run.agent.evaluation_profile:
        return run.agent.evaluation_profile
    profile = db.execute(
        select(EvaluationProfile).where(EvaluationProfile.is_default.is_(True))
    ).scalar_one_or_none()
    if profile is None:
        profile = db.execute(select(EvaluationProfile)).scalars().first()
    if profile is None:
        raise ValueError("No evaluation profile found in database.")
    return profile


def evaluate_run(
    db: Session,
    run: AgentRun,
    override_test_case: Optional[EvaluationTestCase] = None,
) -> Evaluation:
    """
    Evaluate an AgentRun using the agent's EvaluationProfile (default: Standard Agent Quality v1).
    Does not fabricate semantic scores without a reference/test case.
    """
    profile = _get_profile_for_run(db, run)
    criteria = profile.criteria_json

    # Resolve reference specification from test case or ad-hoc reference
    test_case = override_test_case or run.test_case
    ad_hoc = run.ad_hoc_reference_json or {}

    if override_test_case and run.evaluation_test_case_id != override_test_case.id:
        run.evaluation_test_case_id = override_test_case.id

    # If the run itself failed before producing a usable output
    if run.status != "SUCCESS" or not (run.final_output and run.final_output.strip()):
        ev = Evaluation(
            run_id=run.id,
            test_case_id=test_case.id if test_case else None,
            profile_id=profile.id,
            profile_version_snapshot=f"{profile.name} {profile.version}",
            evaluator_type="RULE_BASED",
            status="NOT_APPLICABLE" if run.status == "FAILED" else "NEEDS_REVIEW",
            correctness_score=None,
            relevance_score=None,
            task_completion_score=0.0 if run.status == "FAILED" else None,
            tool_usage_score=None,
            response_quality_score=None,
            overall_score=None,
            passed=None,
            applicable_criteria_json=[],
            effective_weight_sum=0.0,
            matched_facts_json=[],
            missing_facts_json=[],
            explanation=(
                f"Run did not complete successfully (status={run.status}: {run.error_message or 'no output'}). "
                "Execution failure recorded separately from semantic quality."
            ),
        )
        db.add(ev)
        db.commit()
        db.refresh(ev)
        return ev

    # Check if we have a valid reference / test case
    expected_facts: list[str] = []
    required_concepts: list[str] = []
    required_tools: list[str] = []
    reference_answer: Optional[str] = None
    pass_threshold = 70.0

    if test_case is not None:
        expected_facts = list(test_case.expected_facts_json or [])
        required_concepts = list(test_case.required_concepts_json or [])
        required_tools = list(test_case.required_tools_json or [])
        reference_answer = test_case.reference_answer
        pass_threshold = float(test_case.pass_threshold or 70.0)
    elif ad_hoc and (
        ad_hoc.get("reference_answer")
        or ad_hoc.get("expected_facts")
        or ad_hoc.get("required_concepts")
    ):
        expected_facts = list(ad_hoc.get("expected_facts") or [])
        required_concepts = list(ad_hoc.get("required_concepts") or [])
        required_tools = list(ad_hoc.get("required_tools") or [])
        reference_answer = ad_hoc.get("reference_answer")
        pass_threshold = float(ad_hoc.get("pass_threshold") or 70.0)
    else:
        # No reference attached -> NEEDS_REVIEW (PRD Rule 9 & Section 5.6 B)
        ev = Evaluation(
            run_id=run.id,
            test_case_id=None,
            profile_id=profile.id,
            profile_version_snapshot=f"{profile.name} {profile.version}",
            evaluator_type="RULE_BASED",
            status="NEEDS_REVIEW",
            correctness_score=None,
            relevance_score=None,
            task_completion_score=None,
            tool_usage_score=None,
            response_quality_score=None,
            overall_score=None,
            passed=None,
            applicable_criteria_json=[],
            effective_weight_sum=0.0,
            matched_facts_json=[],
            missing_facts_json=[],
            explanation=(
                "No evaluation test case or reference facts were attached to this run. "
                "Marked Needs Review — submit a manual rubric review or attach a test case to score."
            ),
        )
        db.add(ev)
        db.commit()
        db.refresh(ev)
        return ev

    output_text = run.final_output or ""
    norm_output = _normalize_text(output_text)
    raw_lower = output_text.lower()

    # 1. Correctness (40% default): expected facts matching (or reference answer keyword overlap if facts omitted)
    matched_facts: list[str] = []
    missing_facts: list[str] = []
    if expected_facts:
        for fact in expected_facts:
            if _fact_present(norm_output, raw_lower, fact):
                matched_facts.append(fact)
            else:
                missing_facts.append(fact)
        correctness_score = round((len(matched_facts) / len(expected_facts)) * 100.0, 2)
    elif reference_answer:
        ref_tokens = [w for w in _normalize_text(reference_answer).split() if len(w) > 4]
        unique_ref = list(dict.fromkeys(ref_tokens))[:15]
        if unique_ref:
            hits = [w for w in unique_ref if w in norm_output]
            matched_facts = hits
            missing_facts = [w for w in unique_ref if w not in norm_output]
            correctness_score = round((len(hits) / len(unique_ref)) * 100.0, 2)
        else:
            correctness_score = 100.0 if _normalize_text(reference_answer) in norm_output else 50.0
    else:
        correctness_score = None

    # 2. Relevance (20% default, heuristic): required concepts + task term overlap
    if required_concepts:
        concept_hits = sum(1 for c in required_concepts if _fact_present(norm_output, raw_lower, c))
        relevance_score = round((concept_hits / len(required_concepts)) * 100.0, 2)
    else:
        task_terms = [w for w in _normalize_text(run.task_input).split() if len(w) > 3]
        unique_terms = list(dict.fromkeys(task_terms))[:10]
        if unique_terms:
            hits = sum(1 for t in unique_terms if t in norm_output)
            relevance_score = round(min(100.0, (hits / max(1, len(unique_terms))) * 120.0), 2)
        else:
            relevance_score = 80.0 if len(norm_output) > 20 else 40.0

    # 3. Task completion (20% default): run reached SUCCESS and returned substantive output
    if run.status == "SUCCESS" and len(output_text.strip()) >= 15:
        task_completion_score = 100.0
    elif run.status == "SUCCESS":
        task_completion_score = 60.0
    else:
        task_completion_score = 0.0

    # 4. Tool usage (10% default, or N/A if no tools required): verified ONLY from TraceStep records
    if required_tools:
        steps = db.execute(
            select(TraceStep).where(TraceStep.run_id == run.id)
        ).scalars().all()
        used_tools = {
            s.tool_name.lower()
            for s in steps
            if s.tool_name and s.event_type in ("TOOL_START", "TOOL_END") and s.status != "FAILED"
        }
        matched_tools = [t for t in required_tools if t.lower() in used_tools]
        tool_usage_score: Optional[float] = round((len(matched_tools) / len(required_tools)) * 100.0, 2)
        tool_note = (
            f"Verified tools in trace: {matched_tools or ['none']} (required: {required_tools})."
        )
    else:
        tool_usage_score = None
        tool_note = "Tool usage marked N/A (no tools required); remaining weights renormalised."

    # 5. Response quality (10% default, heuristic): length, clarity, no error leaks
    word_count = len(output_text.split())
    quality_points = 0.0
    if word_count >= 12:
        quality_points += 50.0
    elif word_count >= 5:
        quality_points += 30.0
    if "\n" in output_text or "." in output_text:
        quality_points += 30.0
    if not any(err_marker in raw_lower for err_marker in ["traceback", "exception:", "undefined error"]):
        quality_points += 20.0
    response_quality_score = min(100.0, quality_points)

    score_map = {
        "correctness": correctness_score,
        "relevance": relevance_score,
        "task_completion": task_completion_score,
        "tool_usage": tool_usage_score,
        "response_quality": response_quality_score,
    }
    overall_score, applicable_criteria, effective_weight_sum = compute_weighted_score(score_map, criteria)
    passed = bool(overall_score is not None and overall_score >= pass_threshold)

    explanation_parts = [
        f"Evaluated using {profile.name} {profile.version} (pass threshold {pass_threshold:.0f}/100).",
        f"Correctness matched {len(matched_facts)}/{len(matched_facts) + len(missing_facts)} expected facts/terms.",
        "Relevance and Response quality are heuristic rule-based checks.",
        tool_note,
    ]

    ev = Evaluation(
        run_id=run.id,
        test_case_id=test_case.id if test_case else None,
        profile_id=profile.id,
        profile_version_snapshot=f"{profile.name} {profile.version}",
        evaluator_type="RULE_BASED",
        status="EVALUATED",
        correctness_score=correctness_score,
        relevance_score=relevance_score,
        task_completion_score=task_completion_score,
        tool_usage_score=tool_usage_score,
        response_quality_score=response_quality_score,
        overall_score=overall_score,
        passed=passed,
        applicable_criteria_json=applicable_criteria,
        effective_weight_sum=effective_weight_sum,
        matched_facts_json=matched_facts,
        missing_facts_json=missing_facts,
        explanation=" ".join(explanation_parts),
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


def submit_manual_evaluation(
    db: Session,
    run: AgentRun,
    payload: ManualEvaluationRequest,
) -> Evaluation:
    profile = _get_profile_for_run(db, run)
    score_map = {
        "correctness": payload.correctness_score,
        "relevance": payload.relevance_score,
        "task_completion": payload.task_completion_score,
        "tool_usage": payload.tool_usage_score,
        "response_quality": payload.response_quality_score,
    }
    overall_score, applicable_criteria, effective_weight_sum = compute_weighted_score(
        score_map, profile.criteria_json
    )
    passed = bool(overall_score is not None and overall_score >= payload.pass_threshold)

    ev = Evaluation(
        run_id=run.id,
        test_case_id=run.evaluation_test_case_id,
        profile_id=profile.id,
        profile_version_snapshot=f"{profile.name} {profile.version}",
        evaluator_type="HUMAN",
        status="EVALUATED",
        correctness_score=payload.correctness_score,
        relevance_score=payload.relevance_score,
        task_completion_score=payload.task_completion_score,
        tool_usage_score=payload.tool_usage_score,
        response_quality_score=payload.response_quality_score,
        overall_score=overall_score,
        passed=passed,
        applicable_criteria_json=applicable_criteria,
        effective_weight_sum=effective_weight_sum,
        matched_facts_json=[],
        missing_facts_json=[],
        explanation=payload.explanation,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev
