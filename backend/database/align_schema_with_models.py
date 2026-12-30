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

The study group tables also carry unique constraints that the bootstrap
script cannot add on its own, because two of the tables are created by the
alignment itself. Those constraints are added here as well, so a database that
was created before the tables were introduced ends up with the same schema.

Every statement is idempotent, so the module can run on every start-up.

Author: Cavin Otieno
"""

import logging
import re

logger = logging.getLogger(__name__)

# The schema that holds the application tables.
DEFAULT_SCHEMA = "jeseci_academy"

# The study group tables whose unique constraints the alignment maintains.
# The tables are looked up by their identifier, so the identifier columns and
# the attendee registration have to be unique.
CONSTRAINT_TABLES = (
    "study_group_events",
    "study_group_event_attendees",
    "study_group_invites",
)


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


def _column_default(column):
    """
    Render the server side default of a model column.

    A column that is not null needs a default, otherwise the column cannot be
    added to a table that already holds rows.
    """
    default = column.default
    if default is None:
        return None

    argument = getattr(default, "arg", None)
    kind = type(column.type).__name__

    # A timestamp is filled in by the database.
    if kind == "DateTime":
        return "CURRENT_TIMESTAMP"

    if argument is None or callable(argument):
        return None

    if kind == "Boolean":
        return "TRUE" if argument else "FALSE"
    if kind in ("Integer", "BigInteger", "SmallInteger"):
        return str(int(argument))
    if kind == "Float":
        return str(float(argument))
    if kind in ("String", "Text"):
        return "'%s'" % str(argument).replace("'", "''")
    if kind == "DateTime":
        return "CURRENT_TIMESTAMP"

    return None


def _database_type(column):
    """Render the database type for a model column."""
    from sqlalchemy.dialects import postgresql

    # A generated integer key needs a sequence. The application creates these
    # columns by hand, so the sequence has to be part of the type.
    if (
        column.primary_key
        and column.autoincrement is True
        and type(column.type).__name__ == "Integer"
    ):
        return "SERIAL"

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

        model_default = _column_default(column)
        if model_default:
            part += " DEFAULT %s" % model_default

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


def _unique_column_sets(cursor, schema, table):
    """
    Return the column sets that a table already protects with a unique
    constraint.

    A constraint that covers the same columns is enough, the name of the
    constraint does not matter.
    """
    cursor.execute(
        """
        SELECT ARRAY(
                   SELECT a.attname
                   FROM unnest(c.conkey) AS key(attnum)
                   JOIN pg_attribute a
                     ON a.attrelid = c.conrelid AND a.attnum = key.attnum
                   ORDER BY key.attnum
               ) AS columns
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE c.contype = 'u' AND n.nspname = %s AND t.relname = %s
        """,
        (schema, table),
    )

    return {frozenset(row[0]) for row in cursor.fetchall()}


def _model_unique_constraints(table):
    """Return the unique constraints that a model declares."""
    from sqlalchemy import UniqueConstraint

    constraints = []

    for constraint in table.constraints:
        if not isinstance(constraint, UniqueConstraint):
            continue

        columns = [column.name for column in constraint.columns]
        if not columns:
            continue

        constraints.append((constraint.name, columns))

    return constraints


def _apply_unique_constraints(cursor, schema, table):
    """
    Add the unique constraints that a model declares and the table misses.

    A constraint is skipped when the table already protects the same columns.
    It is also skipped when the table holds duplicate values for those
    columns, because the database refuses to add the constraint in that case.
    """
    existing = _unique_column_sets(cursor, schema, table.name)
    applied = []

    for name, columns in _model_unique_constraints(table):
        if frozenset(columns) in existing:
            continue

        quoted = ", ".join('"%s"' % column for column in columns)

        cursor.execute(
            'SELECT %s FROM %s."%s" GROUP BY %s HAVING COUNT(*) > 1 LIMIT 1'
            % (quoted, schema, table.name, quoted)
        )
        if cursor.fetchone() is not None:
            logger.warning(
                "Schema alignment skipped the unique constraint on %s.%s, "
                "the table holds duplicate values" % (schema, table.name)
            )
            continue

        constraint_name = name or "uq_%s_%s" % (table.name, "_".join(columns))
        statement = 'ALTER TABLE %s."%s" ADD CONSTRAINT "%s" UNIQUE (%s)' % (
            schema,
            table.name,
            constraint_name,
            quoted,
        )
        cursor.execute(statement)

        applied.append(statement)
        existing.add(frozenset(columns))

    return applied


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
            model_default = _column_default(column)

            if not column.nullable:
                default = model_default or _default_for(database_type)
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

            if model_default:
                statement = (
                    "ALTER TABLE %s.%s ADD COLUMN IF NOT EXISTS %s %s DEFAULT %s"
                    % (schema, table_name, quoted, database_type, model_default)
                )
            else:
                statement = (
                    "ALTER TABLE %s.%s ADD COLUMN IF NOT EXISTS %s %s"
                    % (schema, table_name, quoted, database_type)
                )
            cursor.execute(statement)
            applied.append(statement)

    # The study group tables carry unique constraints that the bootstrap
    # script cannot add, because two of the tables are created by the
    # alignment itself.
    models = {table.name: table for table in Base.metadata.tables.values()}

    for table_name in CONSTRAINT_TABLES:
        table = models.get(table_name)
        if table is None:
            continue

        if table_name not in _existing_tables(cursor, schema):
            continue

        applied.extend(_apply_unique_constraints(cursor, schema, table))

    if applied:
        logger.info(
            "Schema alignment added %d statement(s) declared by the models", len(applied)
        )
    else:
        logger.info("Schema alignment found no missing columns")

    return applied
