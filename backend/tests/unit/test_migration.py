import psycopg
import pytest

TABLES = {
    "sessions",
    "runs",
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
    "subtasks",
    "run_checkpoints",
    "thread_turns",
}
SHARED = {"collection_versions"}  # fixture collections belong to nobody


def _tables(conn: psycopg.Connection[tuple[object, ...]]) -> set[str]:
    rows = conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
    )
    return {str(r[0]) for r in rows}


@pytest.mark.db
def test_migration_0000_creates_every_table(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        found = _tables(conn)
    assert found >= TABLES
    # `users` is WP01's (migration 0101), which the shared database also has applied.


@pytest.mark.db
def test_person_owned_tables_have_a_uuid_user_id_and_an_index(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        typed = {
            str(r[0]): str(r[1])
            for r in conn.execute(
                "SELECT table_name, data_type FROM information_schema.columns "
                "WHERE column_name='user_id' AND table_schema='public'"
            )
        }
        indexed = {
            str(r[0])
            for r in conn.execute(
                "SELECT tablename FROM pg_indexes WHERE schemaname='public' "
                "AND indexdef ~ '\\(user_id[,)]'"
            )
        }
    owned = TABLES - SHARED
    assert set(typed) == owned
    assert set(typed.values()) == {"uuid"}
    assert indexed >= owned


@pytest.mark.db
def test_step_records_is_append_only_by_shape(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        pk = conn.execute(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid=i.indrelid "
            "AND a.attnum = ANY(i.indkey) "
            "WHERE i.indrelid='step_records'::regclass AND i.indisprimary"
        ).fetchall()
    assert [r[0] for r in pk] == ["seq"]  # step_id is not unique: every event is a row
