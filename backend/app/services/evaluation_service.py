import math
import re
from typing import Any, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.entities import (
    AgentRun,
    Evaluation,
    EvaluationProfile,
    EvaluationTestCase,
    TraceStep,
)
from app.schemas.evaluations import ManualEvaluationRequest

KNOWN_CRITERIA_KEYS = {
    "correctness",
    "relevance",
    "task_completion",
    "tool_usage",
    "response_quality",
}

_NEGATION_WORDS = (
    "not",
    "no",
    "never",
    "none",
    "neither",
    "nor",
    "cannot",
    "can't",
    "cant",
    "isn't",
    "isnt",
    "aren't",
    "arent",
    "doesn't",
    "doesnt",
    "don't",
    "dont",
    "won't",
    "wont",
    "without",
    "ineligible",
    "unavailable",
    "excluded",
    "denied",
    "prohibited",
    "invalid",
)

_UNSUPPORTED_MARKERS = (
    "does not contain verified reference information",
    "insufficient information in local demo",
)


def _normalize_text(text: str) -> str:
    lowered = text.lower()
    # Remove commas inside numbers (e.g. $1,000.00 -> $1000.00)
    lowered = re.sub(r"(?<=\d),(?=\d)", "", lowered)
    # Preserve apostrophes in contractions like isn't / don't while turning other punctuation into spaces
    cleaned = re.sub(r"[^\w\s.']", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _fact_regex(fact: str) -> re.Pattern[str]:
    norm_fact = _normalize_text(fact)
    # Match numeric integers against .00 variants (e.g., 1000 matches 1000.00)
    if re.fullmatch(r"\d+", norm_fact):
        return re.compile(rf"(?<!\w){re.escape(norm_fact)}(?:\.0+)?(?!\w)")
    return re.compile(rf"(?<!\w){re.escape(norm_fact)}(?!\w)")


def _assess_fact(output_text: str, fact: str) -> str:
    """
    Boundary- and negation-aware deterministic fact matcher.
    Returns one of: 'matched', 'contradicted', 'missing'.
    """
    norm_fact = _normalize_text(fact)
    if not norm_fact:
        return "matched"

    # Split into sentence-like clauses so negation in an unrelated sentence doesn't pollute
    clauses = re.split(r"[.!?\n;]+", output_text)
    pat = _fact_regex(fact)
    fact_words = set(norm_fact.split())

    found_positive = False
    found_contradicted = False

    for clause in clauses:
        norm_clause = _normalize_text(clause)
        if not norm_clause:
            continue
        match = pat.search(norm_clause)
        if match:
            prefix = norm_clause[: match.start()].strip()
            suffix = norm_clause[match.end() :].strip()
            pre_tokens = prefix.split()[-6:]
            post_tokens = suffix.split()[:3]

            # Ignore negation words that are inside the expected fact itself (e.g., "zero")
            neg_in_pre = any(t in _NEGATION_WORDS and t not in fact_words for t in pre_tokens)
            # Check immediate post-negation like "30 days is not allowed"
            neg_in_post = any(t in ("not", "unavailable", "ineligible", "excluded", "denied") for t in post_tokens)

            if neg_in_pre or neg_in_post:
                found_contradicted = True
            else:
                found_positive = True

    if found_contradicted:
        return "contradicted"
    if found_positive:
        return "matched"

    # Simple unit-value contradiction check (e.g. expected "30 days" vs "14 days" in output)
    unit_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s+([a-z]+(?:\s+[a-z]+)?)", norm_fact)
    if unit_match:
        expected_num, unit_phrase = unit_match.group(1), unit_match.group(2)
        alt_matches = re.findall(
            rf"(?<!\w)(\d+(?:\.\d+)?)\s+{re.escape(unit_phrase)}(?!\w)",
            _normalize_text(output_text),
        )
        if any(float(m) != float(expected_num) for m in alt_matches):
            return "contradicted"

    return "missing"


def validate_rubric_criteria(criteria: list[dict[str, Any]]) -> None:
    if not criteria:
        raise ValueError("Evaluation profile must contain at least one criterion.")
    seen_keys: set[str] = set()
    total_weight = 0.0
    for item in criteria:
        key = item.get("key")
        if key not in KNOWN_CRITERIA_KEYS:
            raise ValueError(f"Unknown rubric criterion key '{key}'.")
        if key in seen_keys:
            raise ValueError(f"Duplicate rubric criterion key '{key}'.")
        seen_keys.add(key)

        weight = item.get("weight")
        if not isinstance(weight, (int, float)) or isinstance(weight, bool) or not math.isfinite(weight):
            raise ValueError(f"Weight for '{key}' must be a finite number.")
        if weight < 0:
            raise ValueError(f"Weight for '{key}' cannot be negative.")
        total_weight += float(weight)

    if total_weight <= 0:
        raise ValueError("Total configured rubric weight sum must be greater than zero.")


def compute_weighted_score(
    scores: dict[str, Optional[float]],
    criteria: list[dict[str, Any]],
) -> tuple[Optional[float], list[dict[str, Any]], float]:
    """
    Validate rubric criteria and score bounds (0..100), exclude N/A criteria,
    and renormalise remaining weights.
    """
    validate_rubric_criteria(criteria)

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

        if not isinstance(score, (int, float)) or isinstance(score, bool) or not math.isfinite(score):
            raise ValueError(f"Score for '{key}' must be a finite number.")
        if score < 0.0 or score > 100.0:
            raise ValueError(f"Score for '{key}' must be within 0..100.")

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


def _resolve_profile_spec(db: Session, run: AgentRun) -> tuple[int, str, list[dict[str, Any]]]:
    if run.eval_profile_snapshot_json:
        snap = run.eval_profile_snapshot_json
        return (
            int(snap["id"]),
            f"{snap['name']} {snap['version']}",
            list(snap["criteria"]),
        )
    profile = None
    if run.agent and run.agent.evaluation_profile:
        profile = run.agent.evaluation_profile
    if profile is None:
        profile = db.execute(
            select(EvaluationProfile).where(EvaluationProfile.is_default.is_(True))
        ).scalar_one_or_none()
    if profile is None:
        profile = db.execute(select(EvaluationProfile)).scalars().first()
    if profile is None:
        raise ValueError("No evaluation profile found in database.")
    return profile.id, f"{profile.name} {profile.version}", list(profile.criteria_json)


def _persist_evaluation(db: Session, run: AgentRun, ev: Evaluation) -> Evaluation:
    db.execute(
        update(Evaluation)
        .where(Evaluation.run_id == run.id, Evaluation.is_latest.is_(True))
        .values(is_latest=False)
    )
    ev.is_latest = True
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


def _extract_numbers_from_text(text: str) -> list[float]:
    cleaned = re.sub(r"(?<=\d),(?=\d)", "", text)
    nums = []
    for tok in re.findall(r"-?\d+(?:\.\d+)?", cleaned):
        try:
            nums.append(float(tok))
        except ValueError:
            pass
    return nums


def evaluate_run(
    db: Session,
    run: AgentRun,
    override_test_case: Optional[EvaluationTestCase] = None,
) -> Evaluation:
    """
    Evaluate an AgentRun using its snapshotted profile and test-case definition.
    Respects agent evaluation_mode and never fabricates semantic accuracy without references.
    """
    profile_id, profile_version_label, criteria = _resolve_profile_spec(db, run)

    # Resolve reference specification from override -> run test_case_snapshot -> live test_case -> ad_hoc
    ref_spec: Optional[dict[str, Any]] = None
    used_tc_id: Optional[int] = run.evaluation_test_case_id

    if override_test_case is not None:
        used_tc_id = override_test_case.id
        run.evaluation_test_case_id = override_test_case.id
        ref_spec = {
            "id": override_test_case.id,
            "version": getattr(override_test_case, "version", 1) or 1,
            "name": override_test_case.name,
            "reference_answer": override_test_case.reference_answer,
            "expected_facts": list(override_test_case.expected_facts_json or []),
            "required_concepts": list(override_test_case.required_concepts_json or []),
            "required_tools": list(override_test_case.required_tools_json or []),
            "expected_outcome": override_test_case.expected_outcome,
            "expected_outcome_checks": override_test_case.expected_outcome_checks_json,
            "pass_threshold": float(override_test_case.pass_threshold or 70.0),
        }
    elif run.test_case_snapshot_json:
        ref_spec = dict(run.test_case_snapshot_json)
        used_tc_id = ref_spec.get("id") or run.evaluation_test_case_id
    elif run.test_case is not None:
        tc = run.test_case
        ref_spec = {
            "id": tc.id,
            "version": getattr(tc, "version", 1) or 1,
            "name": tc.name,
            "reference_answer": tc.reference_answer,
            "expected_facts": list(tc.expected_facts_json or []),
            "required_concepts": list(tc.required_concepts_json or []),
            "required_tools": list(tc.required_tools_json or []),
            "expected_outcome": tc.expected_outcome,
            "expected_outcome_checks": tc.expected_outcome_checks_json,
            "pass_threshold": float(tc.pass_threshold or 70.0),
        }
    elif run.ad_hoc_reference_json:
        ad_hoc = run.ad_hoc_reference_json
        if (
            ad_hoc.get("reference_answer")
            or ad_hoc.get("expected_facts")
            or ad_hoc.get("required_concepts")
            or ad_hoc.get("expected_outcome_checks")
        ):
            ref_spec = {
                "id": None,
                "version": 1,
                "name": "Ad-hoc reference",
                "reference_answer": ad_hoc.get("reference_answer"),
                "expected_facts": list(ad_hoc.get("expected_facts") or []),
                "required_concepts": list(ad_hoc.get("required_concepts") or []),
                "required_tools": list(ad_hoc.get("required_tools") or []),
                "expected_outcome": ad_hoc.get("expected_outcome") or "Answer returned",
                "expected_outcome_checks": ad_hoc.get("expected_outcome_checks"),
                "pass_threshold": float(ad_hoc.get("pass_threshold") or 70.0),
            }

    # 1. Execution failure path: do not fabricate semantic quality scores
    if run.status != "SUCCESS" or not (run.final_output and run.final_output.strip()):
        return _persist_evaluation(
            db,
            run,
            Evaluation(
                run_id=run.id,
                test_case_id=used_tc_id,
                profile_id=profile_id,
                profile_version_snapshot=profile_version_label,
                evaluator_type="RULE_BASED",
                status="NOT_APPLICABLE",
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
                contradicted_facts_json=[],
                test_case_snapshot_json=ref_spec,
                explanation=(
                    f"Run did not complete successfully (status={run.status}: {run.error_message or 'no output'}). "
                    "Execution failure is recorded separately and semantic evaluation is Not Applicable."
                ),
            ),
        )

    # 2. Check evaluation_mode from run snapshot (respect "Needs review" unless explicit manual evaluation)
    eval_mode = "Reference-based"
    if run.agent_config_snapshot_json:
        eval_mode = run.agent_config_snapshot_json.get("evaluation_mode", "Reference-based")
    elif run.agent is not None:
        eval_mode = run.agent.evaluation_mode

    if eval_mode == "Needs review" and override_test_case is None:
        return _persist_evaluation(
            db,
            run,
            Evaluation(
                run_id=run.id,
                test_case_id=used_tc_id,
                profile_id=profile_id,
                profile_version_snapshot=profile_version_label,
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
                contradicted_facts_json=[],
                test_case_snapshot_json=ref_spec,
                explanation=(
                    "Agent evaluation_mode is set to 'Needs review'; automatic scoring was skipped. "
                    "Submit a manual rubric review or attach/trigger Reference-based evaluation."
                ),
            ),
        )

    # 3. No usable reference -> NEEDS_REVIEW
    if ref_spec is None:
        return _persist_evaluation(
            db,
            run,
            Evaluation(
                run_id=run.id,
                test_case_id=None,
                profile_id=profile_id,
                profile_version_snapshot=profile_version_label,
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
                contradicted_facts_json=[],
                test_case_snapshot_json=None,
                explanation=(
                    "No evaluation test case or reference facts were attached to this run. "
                    "Marked Needs Review — submit a manual rubric review or attach a test case to score."
                ),
            ),
        )

    output_text = run.final_output or ""
    raw_lower = output_text.lower()
    expected_facts = list(ref_spec.get("expected_facts") or [])
    required_concepts = list(ref_spec.get("required_concepts") or [])
    required_tools = list(ref_spec.get("required_tools") or [])
    reference_answer = ref_spec.get("reference_answer")
    outcome_checks = ref_spec.get("expected_outcome_checks")
    pass_threshold = float(ref_spec.get("pass_threshold") or 70.0)

    # A. Correctness (40% default): boundary & negation-aware fact matching
    matched_facts: list[str] = []
    missing_facts: list[str] = []
    contradicted_facts: list[str] = []
    correctness_note = ""

    if expected_facts:
        for fact in expected_facts:
            verdict = _assess_fact(output_text, fact)
            if verdict == "matched":
                matched_facts.append(fact)
            elif verdict == "contradicted":
                contradicted_facts.append(fact)
            else:
                missing_facts.append(fact)
        correctness_score: Optional[float] = round((len(matched_facts) / len(expected_facts)) * 100.0, 2)
        correctness_note = (
            f"Deterministic rule-based fact check: {len(matched_facts)}/{len(expected_facts)} matched"
            + (f", {len(contradicted_facts)} contradicted" if contradicted_facts else "")
            + "."
        )
    elif reference_answer:
        ref_tokens = [w for w in _normalize_text(reference_answer).split() if len(w) > 4]
        unique_ref = list(dict.fromkeys(ref_tokens))[:15]
        if unique_ref:
            for w in unique_ref:
                verdict = _assess_fact(output_text, w)
                if verdict == "matched":
                    matched_facts.append(w)
                elif verdict == "contradicted":
                    contradicted_facts.append(w)
                else:
                    missing_facts.append(w)
            correctness_score = round((len(matched_facts) / len(unique_ref)) * 100.0, 2)
        else:
            correctness_score = 100.0 if _assess_fact(output_text, reference_answer) == "matched" else 0.0
        correctness_note = (
            "Heuristic reference-answer keyword overlap only (no structured expected_facts); "
            "does not verify full natural-language semantics."
        )
    else:
        correctness_score = None
        correctness_note = "Correctness marked N/A (no expected facts or reference answer)."

    # B. Relevance (20% default, heuristic): boundary-aware concept coverage (no query-echo scoring)
    if required_concepts:
        concept_hits = sum(1 for c in required_concepts if _assess_fact(output_text, c) == "matched")
        relevance_score: Optional[float] = round((concept_hits / len(required_concepts)) * 100.0, 2)
        relevance_note = f"Heuristic concept coverage: {concept_hits}/{len(required_concepts)} required concepts matched."
    elif reference_answer:
        ref_concepts = [w for w in _normalize_text(reference_answer).split() if len(w) > 4]
        unique_rc = list(dict.fromkeys(ref_concepts))[:10]
        if unique_rc:
            hits = sum(1 for w in unique_rc if _assess_fact(output_text, w) == "matched")
            # Cap heuristic overlap when no explicit required_concepts exist
            relevance_score = round(min(75.0, (hits / len(unique_rc)) * 100.0), 2)
        else:
            relevance_score = None
        relevance_note = "Heuristic reference overlap (capped at 75 without explicit required_concepts)."
    else:
        relevance_score = None
        relevance_note = "Relevance marked N/A (no required_concepts or reference answer)."

    # C. Tool usage (10% default, or N/A if no tools required): verified from persisted successful TraceSteps
    steps = db.execute(select(TraceStep).where(TraceStep.run_id == run.id)).scalars().all()
    successful_tools = {
        s.tool_name.lower()
        for s in steps
        if s.tool_name and s.event_type in ("TOOL_END", "RETRIEVAL") and s.status == "SUCCESS"
    }
    if required_tools:
        matched_tools = [t for t in required_tools if t.lower() in successful_tools]
        tool_usage_score: Optional[float] = round((len(matched_tools) / len(required_tools)) * 100.0, 2)
        tool_note = f"Verified successful tools in trace: {matched_tools or ['none']} (required: {required_tools})."
    else:
        tool_usage_score = None
        tool_note = "Tool usage marked N/A (no tools required); remaining weights renormalised."

    # D. Task completion (20% default): deterministic structured checks ONLY (never character length!)
    is_unsupported_fallback = any(marker in raw_lower for marker in _UNSUPPORTED_MARKERS)
    check_results: list[tuple[str, bool]] = []

    if outcome_checks and isinstance(outcome_checks, dict):
        req_status = outcome_checks.get("required_status")
        if req_status:
            check_results.append(("terminal_status", run.status == req_status))

        req_check_tools = outcome_checks.get("required_tools")
        if req_check_tools:
            check_results.append(
                ("required_tools", all(t.lower() in successful_tools for t in req_check_tools))
            )

        if outcome_checks.get("disallow_unsupported_fallback", True):
            check_results.append(("not_unsupported_fallback", not is_unsupported_fallback))

        min_ratio = outcome_checks.get("min_fact_match_ratio")
        if min_ratio is not None and expected_facts:
            ratio = len(matched_facts) / len(expected_facts)
            check_results.append(
                ("expected_facts_ratio", ratio >= float(min_ratio) and len(contradicted_facts) == 0)
            )

        exp_num = outcome_checks.get("expected_numeric_result")
        if isinstance(exp_num, dict) and "value" in exp_num:
            target_val = float(exp_num["value"])
            tol = float(exp_num.get("tolerance", 0.01))
            found_nums = _extract_numbers_from_text(output_text)
            check_results.append(
                ("expected_numeric_result", any(abs(n - target_val) <= tol for n in found_nums))
            )
    elif expected_facts or required_tools:
        # Derive deterministic outcome checks from structured facts/tools when explicit checks dict omitted
        check_results.append(("not_unsupported_fallback", not is_unsupported_fallback))
        if expected_facts:
            check_results.append(
                (
                    "all_facts_uncontradicted",
                    len(matched_facts) == len(expected_facts) and len(contradicted_facts) == 0,
                )
            )
        if required_tools:
            check_results.append(
                ("required_tools", all(t.lower() in successful_tools for t in required_tools))
            )

    if check_results:
        if is_unsupported_fallback and (
            not isinstance(outcome_checks, dict) or outcome_checks.get("disallow_unsupported_fallback", True)
        ):
            task_completion_score: Optional[float] = 0.0
            completion_note = "Structured completion failed: agent returned an unsupported-topic fallback response."
        else:
            passed_checks = sum(1 for _name, ok in check_results if ok)
            task_completion_score = round((passed_checks / len(check_results)) * 100.0, 2)
            completion_note = (
                f"Structured completion checks: {passed_checks}/{len(check_results)} passed "
                f"({', '.join(f'{n}:{'ok' if ok else 'fail'}' for n, ok in check_results)})."
            )
    else:
        task_completion_score = None
        completion_note = "Task completion marked N/A (no machine-checkable outcome specification)."

    # E. Response quality (10% default, clearly labelled formatting/leakage heuristic)
    has_leak = any(
        err_marker in raw_lower
        for err_marker in ("traceback (most recent call last)", "syntaxerror:", "keyerror:", "valueerror:")
    )
    word_count = len(output_text.split())
    quality_points = 0.0
    if word_count >= 5 and not is_unsupported_fallback:
        quality_points += 50.0
    elif word_count >= 3:
        quality_points += 25.0
    if not has_leak:
        quality_points += 30.0
    if "." in output_text or "\n" in output_text:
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

    if overall_score is None:
        return _persist_evaluation(
            db,
            run,
            Evaluation(
                run_id=run.id,
                test_case_id=used_tc_id,
                profile_id=profile_id,
                profile_version_snapshot=profile_version_label,
                evaluator_type="RULE_BASED",
                status="NEEDS_REVIEW",
                correctness_score=correctness_score,
                relevance_score=relevance_score,
                task_completion_score=task_completion_score,
                tool_usage_score=tool_usage_score,
                response_quality_score=response_quality_score,
                overall_score=None,
                passed=None,
                applicable_criteria_json=applicable_criteria,
                effective_weight_sum=0.0,
                matched_facts_json=matched_facts,
                missing_facts_json=missing_facts,
                contradicted_facts_json=contradicted_facts,
                test_case_snapshot_json=ref_spec,
                explanation="No applicable rubric criteria could be scored deterministically; marked Needs Review.",
            ),
        )

    passed = bool(overall_score >= pass_threshold)
    explanation = " ".join(
        [
            f"Evaluated using {profile_version_label} (effective weight sum {effective_weight_sum:.0f}%, pass threshold {pass_threshold:.0f}/100).",
            correctness_note,
            relevance_note,
            completion_note,
            tool_note,
            "Response quality is a formatting/non-leakage heuristic only.",
        ]
    )

    return _persist_evaluation(
        db,
        run,
        Evaluation(
            run_id=run.id,
            test_case_id=used_tc_id,
            profile_id=profile_id,
            profile_version_snapshot=profile_version_label,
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
            contradicted_facts_json=contradicted_facts,
            test_case_snapshot_json=ref_spec,
            explanation=explanation,
        ),
    )


def submit_manual_evaluation(
    db: Session,
    run: AgentRun,
    payload: ManualEvaluationRequest,
) -> Evaluation:
    profile_id, profile_version_label, criteria = _resolve_profile_spec(db, run)
    score_map = {
        "correctness": payload.correctness_score,
        "relevance": payload.relevance_score,
        "task_completion": payload.task_completion_score,
        "tool_usage": payload.tool_usage_score,
        "response_quality": payload.response_quality_score,
    }
    overall_score, applicable_criteria, effective_weight_sum = compute_weighted_score(
        score_map, criteria
    )
    passed = bool(overall_score is not None and overall_score >= payload.pass_threshold)

    return _persist_evaluation(
        db,
        run,
        Evaluation(
            run_id=run.id,
            test_case_id=run.evaluation_test_case_id,
            profile_id=profile_id,
            profile_version_snapshot=profile_version_label,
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
            contradicted_facts_json=[],
            test_case_snapshot_json=run.test_case_snapshot_json,
            explanation=payload.explanation,
        ),
    )
