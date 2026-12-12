from typing import Optional

from pydantic import BaseModel


class DashboardSummaryOut(BaseModel):
    total_runs: int
    successful_runs: int
    failed_runs: int
    active_runs: int
    cancelled_runs: int
    terminal_runs: int
    success_rate: Optional[float]
    failure_rate: Optional[float]
    avg_latency_ms: Optional[float]
    avg_eval_score: Optional[float]
    evaluated_runs_count: int
    reported_input_tokens: Optional[int]
    reported_output_tokens: Optional[int]
    reported_total_tokens: Optional[int]
    active_agents_count: int
    demo_run_count: int
    live_run_count: int


class AgentPerformanceOut(BaseModel):
    agent_id: int
    agent_key: str
    name: str
    category: str
    mode: str
    provider: str
    model_id: Optional[str]
    is_active: bool
    total_runs: int
    successful_runs: int
    failed_runs: int
    success_rate: Optional[float]
    avg_latency_ms: Optional[float]
    avg_eval_score: Optional[float]
    reported_total_tokens: Optional[int]


class TimeSeriesPoint(BaseModel):
    bucket: str
    total_runs: int
    successful_runs: int
    failed_runs: int
    avg_latency_ms: Optional[float]
    avg_eval_score: Optional[float]


class AnalyticsOut(BaseModel):
    summary: DashboardSummaryOut
    series: list[TimeSeriesPoint]
    agent_performance: list[AgentPerformanceOut]
