"""Contrôle l'aller-retour de la migration sur un profil existant."""

from importlib import import_module

import peewee
import pytest
from peewee_migrate import Migrator


@pytest.mark.unit
def test_staged_patch_edited_flag_migration() -> None:
    migration = import_module("ankidraft.database.migrations.054_staged_patch_edited_flag")
    database = peewee.SqliteDatabase(":memory:")
    with database.connection_context():
        database.execute_sql("CREATE TABLE staged_patches (id INTEGER PRIMARY KEY)")
        database.execute_sql("INSERT INTO staged_patches (id) VALUES (1)")
        migrator = Migrator(database)
        migration.migrate(migrator, database, fake=True)
        assert [column.name for column in database.get_columns("staged_patches")] == ["id"]
        migration.migrate(migrator, database)
        migration.migrate(migrator, database)
        assert database.execute_sql("SELECT was_edited_by_user FROM staged_patches").fetchall() == [(0,)]
        migration.rollback(migrator, database)
        migration.rollback(migrator, database)
        assert [column.name for column in database.get_columns("staged_patches")] == ["id"]
        assert database.execute_sql("SELECT id FROM staged_patches").fetchall() == [(1,)]
