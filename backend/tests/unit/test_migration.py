import psycopg
import pytest

TABLES = {
    "users",
    "sessions",
    "step_records",
    "code_runs",
    "tool_calls",
    "model_calls",
    "artifacts",
    "collection_versions",
    "sources",
    "excerpts",
    "findings",
    "approvals",
    "send_records",
    "selections",
    "form_fields",
    "counsel_packets",
    "run_checkpoints",
}


@pytest.mark.db
def test_migration_0000_creates_every_table(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        found = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
            )
        }
    assert found >= TABLES


@pytest.mark.db
def test_person_owned_tables_have_user_id(database_url: str) -> None:
    shared = {"users", "collection_versions", "sessions"}  # sessions has user_id too
    with psycopg.connect(database_url) as conn:
        with_user = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.columns WHERE column_name='user_id'"
            )
        }
    assert (TABLES - {"collection_versions", "users"}) - shared <= with_user
