"""Mémorise si une proposition a été retouchée avant validation."""

from peewee import Database
from peewee_migrate import Migrator


def migrate(migrator: Migrator, database: Database, *, fake: bool = False) -> None:
    if not fake and all(column.name != "was_edited_by_user" for column in database.get_columns("staged_patches")):
        database.execute_sql("ALTER TABLE staged_patches ADD COLUMN was_edited_by_user INTEGER NOT NULL DEFAULT 0")


def rollback(migrator: Migrator, database: Database, *, fake: bool = False) -> None:
    if not fake and any(column.name == "was_edited_by_user" for column in database.get_columns("staged_patches")):
        database.execute_sql("ALTER TABLE staged_patches DROP COLUMN was_edited_by_user")
