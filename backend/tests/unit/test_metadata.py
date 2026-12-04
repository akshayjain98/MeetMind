"""Static checks on the ORM metadata. No database required."""

import pytest
from sqlalchemy import Enum, Uuid

import app.models  # noqa: F401
from app.db.base import Base

EXPECTED_TABLES = {
    "user_profiles",
    "projects",
    "project_documents",
    "project_knowledge",
    "meetings",
    "transcript_segments",
    "ai_answers",
    "prepared_answers",
}


def test_all_required_entities_exist() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


@pytest.mark.parametrize("table_name", sorted(EXPECTED_TABLES))
def test_every_table_has_server_generated_uuid_primary_key(table_name: str) -> None:
    table = Base.metadata.tables[table_name]
    pk = list(table.primary_key.columns)
    assert [c.name for c in pk] == ["id"]
    assert isinstance(pk[0].type, Uuid)
    assert pk[0].server_default is not None


@pytest.mark.parametrize("table_name", sorted(EXPECTED_TABLES))
def test_constraint_names_follow_convention(table_name: str) -> None:
    table = Base.metadata.tables[table_name]
    assert table.primary_key.name == f"pk_{table_name}"
    for fk in table.foreign_key_constraints:
        assert fk.name is not None and str(fk.name).startswith(f"fk_{table_name}_")


def test_enums_are_stored_as_varchar_with_check_constraint() -> None:
    enum_types = [
        col.type
        for table in Base.metadata.tables.values()
        for col in table.columns
        if isinstance(col.type, Enum)
    ]
    assert enum_types, "expected at least one enum column"
    for enum_type in enum_types:
        assert enum_type.native_enum is False, enum_type
        assert enum_type.create_constraint is True, enum_type
        # DB stores the lowercase value, not the Python member name.
        assert all(v == v.lower() for v in enum_type.enums), enum_type


@pytest.mark.parametrize("table_name", sorted(EXPECTED_TABLES - {"user_profiles"}))
def test_child_tables_cascade_from_their_owner(table_name: str) -> None:
    """Every ownership FK must cascade so deleting a profile/project leaves no orphans."""
    owner_fks = {"profile_id", "project_id", "meeting_id"}
    fks = [
        fk
        for fk in Base.metadata.tables[table_name].foreign_key_constraints
        if fk.column_keys[0] in owner_fks
    ]
    assert fks, f"{table_name} has no owner FK"
    assert all(fk.ondelete == "CASCADE" for fk in fks)
