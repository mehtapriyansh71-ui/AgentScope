from sqlalchemy import Engine, text

MIGRATION_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "trace_steps": [
        ("span_id", "VARCHAR(64)"),
        ("parent_span_id", "VARCHAR(64)"),
    ],
    "evaluation_test_cases": [
        ("expected_outcome_checks_json", "JSON"),
        ("version", "INTEGER NOT NULL DEFAULT 1"),
    ],
    "agent_runs": [
        ("agent_config_snapshot_json", "JSON"),
        ("test_case_snapshot_json", "JSON"),
        ("eval_profile_snapshot_json", "JSON"),
    ],
    "evaluations": [
        ("contradicted_facts_json", "JSON"),
        ("test_case_snapshot_json", "JSON"),
        ("is_latest", "BOOLEAN NOT NULL DEFAULT 1"),
    ],
    "comparisons": [
        ("evaluation_profile_id", "INTEGER REFERENCES evaluation_profiles(id)"),
        ("evaluation_profile_snapshot_json", "JSON"),
        ("test_case_snapshot_json", "JSON"),
    ],
}


def run_sqlite_migrations(engine: Engine) -> None:
    """
    Idempotent SQLite schema migration helper.
    Inspects existing tables via PRAGMA table_info and appends any missing columns
    without dropping or modifying existing user records.
    """
    with engine.begin() as conn:
        for table_name, columns in MIGRATION_COLUMNS.items():
            existing_rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            if not existing_rows:
                continue
            existing_cols = {row[1] for row in existing_rows}
            for col_name, col_def in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))

        conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_trace_steps_span_id ON trace_steps (span_id)")
        )
        # Ensure legacy evaluation rows have deterministic is_latest flag
        conn.execute(
            text(
                """
                UPDATE evaluations
                SET is_latest = CASE
                    WHEN id = (
                        SELECT e2.id FROM evaluations e2
                        WHERE e2.run_id = evaluations.run_id
                        ORDER BY e2.created_at DESC, e2.id DESC
                        LIMIT 1
                    ) THEN 1
                    ELSE 0
                END
                WHERE is_latest IS NULL OR EXISTS (
                    SELECT 1 FROM evaluations e3
                    WHERE e3.run_id = evaluations.run_id AND e3.id != evaluations.id AND e3.is_latest = 1 AND evaluations.is_latest = 1
                )
                """
            )
        )
