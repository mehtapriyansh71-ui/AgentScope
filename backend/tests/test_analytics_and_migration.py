import sqlite3

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.database.migrations import run_sqlite_migrations
from app.database.seed import seed_database
from app.models.entities import Agent, AgentRun
from app.services.analytics_service import get_analytics, get_dashboard_summary
from app.services.execution_service import _execute_run_in_session, create_run_record


def test_analytics_excludes_pending_from_rates_and_demo_from_tokens(test_db_session):
    db = test_db_session()
    try:
        from sqlalchemy import select

        agent = db.execute(select(Agent).where(Agent.agent_key == "gpt-agent")).scalar_one()

        # 1. Create a pending QUEUED run and a completed SUCCESS run
        create_run_record(db, agent=agent, task_input="Pending queued run")
        done_run = create_run_record(db, agent=agent, task_input="20% of 450")
        _execute_run_in_session(db, done_run.run_id)

        summary = get_dashboard_summary(db)
        assert summary.total_runs == 2
        assert summary.active_runs == 1
        assert summary.terminal_runs == 1
        assert summary.successful_runs == 1
        assert summary.success_rate == 100.0
        assert summary.reported_total_tokens is None

        analytics = get_analytics(db)
        assert len(analytics.series) == 1
        assert analytics.series[0].avg_eval_score is None
    finally:
        db.close()


def test_sqlite_migration_preserves_legacy_rows_and_adds_columns(tmp_path):
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE evaluation_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(120) NOT NULL,
            version VARCHAR(40) NOT NULL,
            description TEXT NOT NULL,
            criteria_json JSON NOT NULL,
            is_default BOOLEAN NOT NULL,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE agents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_key VARCHAR(100) UNIQUE NOT NULL,
            name VARCHAR(120) NOT NULL,
            description TEXT NOT NULL,
            category VARCHAR(60) NOT NULL,
            provider VARCHAR(40) NOT NULL,
            model_id VARCHAR(160),
            mode VARCHAR(16) NOT NULL,
            system_instructions TEXT NOT NULL,
            base_url VARCHAR(500),
            credential_ref VARCHAR(120),
            encrypted_api_key TEXT,
            request_timeout_sec INTEGER NOT NULL,
            evaluation_profile_id INTEGER NOT NULL,
            evaluation_mode VARCHAR(32) NOT NULL,
            applicable_suites_json JSON NOT NULL,
            is_builtin BOOLEAN NOT NULL,
            is_active BOOLEAN NOT NULL,
            is_archived BOOLEAN NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE evaluation_test_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(160) NOT NULL,
            description TEXT NOT NULL,
            category VARCHAR(60) NOT NULL,
            task_input TEXT NOT NULL,
            reference_answer TEXT,
            expected_facts_json JSON NOT NULL,
            required_concepts_json JSON NOT NULL,
            required_tools_json JSON NOT NULL,
            expected_outcome VARCHAR(200) NOT NULL,
            pass_threshold FLOAT NOT NULL,
            is_active BOOLEAN NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE comparisons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            comparison_id VARCHAR(64) UNIQUE NOT NULL,
            task_input TEXT NOT NULL,
            test_case_id INTEGER,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE agent_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id VARCHAR(64) UNIQUE NOT NULL,
            comparison_id VARCHAR(64),
            agent_id INTEGER NOT NULL,
            task_input TEXT NOT NULL,
            ad_hoc_reference_json JSON,
            final_output TEXT,
            status VARCHAR(24) NOT NULL,
            mode_snapshot VARCHAR(16) NOT NULL,
            provider_snapshot VARCHAR(40) NOT NULL,
            model_snapshot VARCHAR(160),
            evaluation_test_case_id INTEGER,
            started_at DATETIME,
            completed_at DATETIME,
            duration_ms INTEGER,
            input_tokens INTEGER,
            output_tokens INTEGER,
            error_code VARCHAR(80),
            error_message TEXT,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE trace_steps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            sequence_number INTEGER NOT NULL,
            event_type VARCHAR(48) NOT NULL,
            step_name VARCHAR(120) NOT NULL,
            step_type VARCHAR(48) NOT NULL,
            status VARCHAR(24) NOT NULL,
            started_at DATETIME NOT NULL,
            completed_at DATETIME,
            duration_ms INTEGER,
            input_summary TEXT,
            output_summary TEXT,
            tool_name VARCHAR(100),
            error_code VARCHAR(80),
            error_message TEXT,
            metadata_json JSON NOT NULL
        );
        CREATE TABLE evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            test_case_id INTEGER,
            profile_id INTEGER NOT NULL,
            profile_version_snapshot VARCHAR(40) NOT NULL,
            evaluator_type VARCHAR(24) NOT NULL,
            status VARCHAR(24) NOT NULL,
            correctness_score FLOAT,
            relevance_score FLOAT,
            task_completion_score FLOAT,
            tool_usage_score FLOAT,
            response_quality_score FLOAT,
            overall_score FLOAT,
            passed BOOLEAN,
            applicable_criteria_json JSON NOT NULL,
            effective_weight_sum FLOAT NOT NULL,
            matched_facts_json JSON NOT NULL,
            missing_facts_json JSON NOT NULL,
            explanation TEXT NOT NULL,
            created_at DATETIME NOT NULL
        );
        """
    )
    conn.execute(
        "INSERT INTO evaluation_profiles (name, version, description, criteria_json, is_default, created_at) "
        "VALUES ('Standard Agent Quality', 'v1', 'desc', '[]', 1, '2026-12-12T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO agents (agent_key, name, description, category, provider, model_id, mode, system_instructions, "
        "request_timeout_sec, evaluation_profile_id, evaluation_mode, applicable_suites_json, is_builtin, is_active, is_archived, created_at, updated_at) "
        "VALUES ('gpt-agent', 'GPT Agent', 'desc', 'General', 'demo', NULL, 'DEMO', '', 30, 1, 'Reference-based', '[]', 1, 1, 0, '2026-12-12T00:00:00Z', '2026-12-12T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO agent_runs (run_id, agent_id, task_input, final_output, status, mode_snapshot, provider_snapshot, created_at) "
        "VALUES ('run_legacy_1', 1, 'Legacy prompt', 'Legacy output', 'SUCCESS', 'DEMO', 'demo', '2026-12-12T00:00:00Z')"
    )
    conn.commit()
    conn.close()

    eng = create_engine(f"sqlite:///{legacy_db}")
    run_sqlite_migrations(eng)
    # Run twice to prove idempotency
    run_sqlite_migrations(eng)
    Session = sessionmaker(bind=eng)
    db = Session()
    seed_database(db)
    row = db.query(AgentRun).filter(AgentRun.run_id == "run_legacy_1").one()
    assert row.final_output == "Legacy output"
    cols = {r[1] for r in db.execute(text("PRAGMA table_info(agent_runs)")).fetchall()}
    assert {"agent_config_snapshot_json", "test_case_snapshot_json", "eval_profile_snapshot_json"} <= cols
    db.close()
    eng.dispose()
