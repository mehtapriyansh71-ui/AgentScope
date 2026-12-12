from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EvaluationProfile(Base):
    __tablename__ = "evaluation_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    criteria_json: Mapped[list] = mapped_column(JSON, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_eval_profile_name_version"),
    )


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_key: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="General", nullable=False)
    provider: Mapped[str] = mapped_column(String(40), default="demo", nullable=False)
    model_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    mode: Mapped[str] = mapped_column(String(16), default="DEMO", nullable=False)
    system_instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    base_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    credential_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    encrypted_api_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    request_timeout_sec: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    evaluation_profile_id: Mapped[int] = mapped_column(
        ForeignKey("evaluation_profiles.id"), nullable=False
    )
    evaluation_mode: Mapped[str] = mapped_column(String(32), default="Reference-based", nullable=False)
    applicable_suites_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    evaluation_profile: Mapped["EvaluationProfile"] = relationship("EvaluationProfile")
    runs: Mapped[list["AgentRun"]] = relationship("AgentRun", back_populates="agent")


class EvaluationTestCase(Base):
    __tablename__ = "evaluation_test_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="General", nullable=False)
    task_input: Mapped[str] = mapped_column(Text, nullable=False)
    reference_answer: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expected_facts_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    required_concepts_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    required_tools_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    expected_outcome: Mapped[str] = mapped_column(String(200), default="Answer returned", nullable=False)
    expected_outcome_checks_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    pass_threshold: Mapped[float] = mapped_column(Float, default=70.0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Comparison(Base):
    __tablename__ = "comparisons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comparison_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    task_input: Mapped[str] = mapped_column(Text, nullable=False)
    test_case_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("evaluation_test_cases.id"), nullable=True
    )
    evaluation_profile_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("evaluation_profiles.id"), nullable=True
    )
    evaluation_profile_snapshot_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    test_case_snapshot_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    comparison_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id"), index=True, nullable=False)
    task_input: Mapped[str] = mapped_column(Text, nullable=False)
    ad_hoc_reference_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    agent_config_snapshot_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    test_case_snapshot_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    eval_profile_snapshot_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    final_output: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="QUEUED", index=True, nullable=False)
    mode_snapshot: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_snapshot: Mapped[str] = mapped_column(String(40), nullable=False)
    model_snapshot: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    evaluation_test_case_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("evaluation_test_cases.id"), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )

    agent: Mapped["Agent"] = relationship("Agent", back_populates="runs")
    test_case: Mapped[Optional["EvaluationTestCase"]] = relationship("EvaluationTestCase")
    steps: Mapped[list["TraceStep"]] = relationship(
        "TraceStep", back_populates="run", order_by="TraceStep.sequence_number"
    )
    evaluations: Mapped[list["Evaluation"]] = relationship(
        "Evaluation", back_populates="run", order_by="Evaluation.created_at.desc(), Evaluation.id.desc()"
    )


class TraceStep(Base):
    __tablename__ = "trace_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("agent_runs.id"), index=True, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    span_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    parent_span_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    step_name: Mapped[str] = mapped_column(String(120), nullable=False)
    step_type: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    input_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    output_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tool_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    run: Mapped["AgentRun"] = relationship("AgentRun", back_populates="steps")

    __table_args__ = (
        UniqueConstraint("run_id", "sequence_number", name="uq_trace_run_seq"),
        Index("ix_trace_run_seq", "run_id", "sequence_number"),
    )


class Evaluation(Base):
    __tablename__ = "evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("agent_runs.id"), index=True, nullable=False)
    test_case_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("evaluation_test_cases.id"), nullable=True
    )
    profile_id: Mapped[int] = mapped_column(ForeignKey("evaluation_profiles.id"), nullable=False)
    profile_version_snapshot: Mapped[str] = mapped_column(String(40), nullable=False)
    evaluator_type: Mapped[str] = mapped_column(String(24), default="RULE_BASED", nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    correctness_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    relevance_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    task_completion_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tool_usage_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    response_quality_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    overall_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    passed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    applicable_criteria_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    effective_weight_sum: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    matched_facts_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    missing_facts_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    contradicted_facts_json: Mapped[Optional[list]] = mapped_column(JSON, default=list, nullable=True)
    test_case_snapshot_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    run: Mapped["AgentRun"] = relationship("AgentRun", back_populates="evaluations")
    profile: Mapped["EvaluationProfile"] = relationship("EvaluationProfile")
    test_case: Mapped[Optional["EvaluationTestCase"]] = relationship("EvaluationTestCase")
