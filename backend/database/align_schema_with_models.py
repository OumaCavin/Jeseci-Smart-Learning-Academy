"""
Schema alignment for the SQLAlchemy models.

The SQLAlchemy models describe a richer schema than the bootstrap script
creates. Reading a model column that the database does not have raises an
"UndefinedColumn" error, which breaks the dashboard, the learning paths and
the progress features.

This module compares the model metadata with the live database and adds every
column that the models declare and the database is missing. The comparison
runs against the model metadata rather than a fixed list, so a column that is
added to a model later is picked up automatically.

Every statement is idempotent, so the module can run on every start-up.

Author: Cavin Otieno
"""

import logging
import re

logger = logging.getLogger(__name__)

# The schema that holds the application tables.
DEFAULT_SCHEMA = "jeseci_academy"


def _default_for(database_type):
    """Return a default value for a column that must not be null."""
    kind = database_type.upper()

    if kind.startswith("VARCHAR") or kind.startswith("CHAR") or kind == "TEXT":
        return "''"
    if "INT" in kind or "DOUBLE" in kind or "NUMERIC" in kind or "REAL" in kind:
        return "0"
    if kind == "BOOLEAN":
        return "FALSE"
    if kind.startswith("TIMESTAMP") or kind == "DATE":
        return "CURRENT_TIMESTAMP"
    if kind in ("JSON", "JSONB"):
        return "'{}'::jsonb"
    if kind == "UUID":
        return "gen_random_uuid()"

    return None


def _database_type(column):
    """Render the database type for a model column."""
    from sqlalchemy.dialects import postgresql

    rendered = column.type.compile(dialect=postgresql.dialect())

    # The PostgreSQL dialect renders JSON as JSON, the application uses JSONB.
    if rendered.upper() == "JSON":
        return "JSONB"

    return rendered


def _existing_columns(cursor, schema, table):
    """Return the column names that a table already has."""
    cursor.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        """,
        (schema, table),
    )

    return {row[0] for row in cursor.fetchall()}


def _existing_tables(cursor, schema):
    """Return the tables that the schema already contains."""
    cursor.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = %s
        """,
        (schema,),
    )

    return {row[0] for row in cursor.fetchall()}


def _create_table(cursor, schema, table):
    """
    Create a table that the models declare and the database is missing.

    The table is created without foreign key constraints. A foreign key can
    only be added once every table it references exists, and the bootstrap
    script does not create all of them.
    """
    from sqlalchemy.dialects import postgresql

    dialect = postgresql.dialect()
    parts = []
    primary_key = [column.name for column in table.primary_key.columns]

    for column in table.columns:
        part = '"%s" %s' % (column.name, _database_type(column))

        if not column.nullable:
            part += " NOT NULL"

        parts.append(part)

    if primary_key:
        parts.append(
            "PRIMARY KEY (%s)" % ", ".join('"%s"' % name for name in primary_key)
        )

    statement = 'CREATE TABLE IF NOT EXISTS %s."%s" (%s)' % (
        schema,
        table.name,
        ", ".join(parts),
    )
    cursor.execute(statement)

    return statement


def align_schema_with_models(cursor, schema=DEFAULT_SCHEMA):
    """
    Create every table and column that the models declare and the database is
    missing.

    Args:
        cursor: An open database cursor.
        schema: The schema that holds the application tables.

    Returns:
        The list of statements that were applied.
    """
    from backend.database.models import Base

    applied = []

    for table in Base.metadata.tables.values():
        if table.schema != schema and table.schema is not None:
            continue

        if table.name not in _existing_tables(cursor, schema):
            applied.append(_create_table(cursor, schema, table))

    # The metadata is iterated directly rather than through sorted_tables,
    # because sorting resolves every foreign key and one of the references in
    # the models points at a table that the bootstrap script does not create.
    for table in Base.metadata.tables.values():
        if table.schema != schema and table.schema is not None:
            continue

        table_name = table.name
        existing = _existing_columns(cursor, schema, table_name)

        for column in table.columns:
            if column.name in existing:
                continue

            database_type = _database_type(column)
            quoted = '"%s"' % column.name

            if not column.nullable:
                default = _default_for(database_type)
                if default is None:
                    statement = (
                        "ALTER TABLE %s.%s ADD COLUMN IF NOT EXISTS %s %s"
                        % (schema, table_name, quoted, database_type)
                    )
                    cursor.execute(statement)
                    applied.append(statement)
                    continue

                statement = (
                    "ALTER TABLE %s.%s ADD COLUMN IF NOT EXISTS %s %s DEFAULT %s"
                    % (schema, table_name, quoted, database_type, default)
                )
                cursor.execute(statement)
                applied.append(statement)

                statement = (
                    "ALTER TABLE %s.%s ALTER COLUMN %s SET NOT NULL"
                    % (schema, table_name, quoted)
                )
                cursor.execute(statement)
                applied.append(statement)
                continue

            statement = (
                "ALTER TABLE %s.%s ADD COLUMN IF NOT EXISTS %s %s"
                % (schema, table_name, quoted, database_type)
            )
            cursor.execute(statement)
            applied.append(statement)

    if applied:
        logger.info(
            "Schema alignment added %d column(s) declared by the models", len(applied)
        )
    else:
        logger.info("Schema alignment found no missing columns")

    return applied
