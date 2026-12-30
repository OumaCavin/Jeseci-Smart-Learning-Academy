#!/usr/bin/env python3
"""
Mentorship and Administration Gap Store Module

This module implements the store functions that sit behind the mentorship
walkers and the administrative walkers of the academy:

- listing the mentorship requests that involve the caller
- cancelling a mentorship request that the caller sent
- database statistics for the administration dashboard
- the table inventory of the schema
- the user activity log and the user activity statistics

Every function returns a plain dictionary. On success the dictionary holds
"success": True together with the payload, on failure it holds
"success": False and a human readable "error" message. No function raises.

The caller identity arrives as a string, the public users.user_id value taken
from the request context. It is resolved to the numeric users.id inside every
function.
"""

import os
import sys
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

# Ensure proper path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from logger_config import logger
import psycopg2
from psycopg2 import extras, sql

# Database configuration
DB_SCHEMA = os.getenv("DB_SCHEMA", "jeseci_academy")

# Statuses accepted by the mentorship request listing
MENTORSHIP_STATUSES = ("pending", "accepted", "rejected", "completed", "cancelled")

# Periods accepted by the activity log listing
DATE_RANGES = {
    "day": "1 day",
    "week": "7 days",
    "month": "1 month",
    "year": "1 year",
}


def get_db_connection():
    """Get database connection"""
    postgres_host = os.getenv("POSTGRES_HOST", "localhost")
    postgres_port = int(os.getenv("POSTGRES_PORT", 5432))
    postgres_db = os.getenv("POSTGRES_DB", "jeseci_learning_academy")
    postgres_user = os.getenv("POSTGRES_USER", "jeseci_academy_user")
    postgres_password = os.getenv("POSTGRES_PASSWORD", "REDACTED_BY_CAVIN")

    return psycopg2.connect(
        host=postgres_host,
        port=postgres_port,
        database=postgres_db,
        user=postgres_user,
        password=postgres_password
    )


# ==============================================================================
# HELPERS
# ==============================================================================

def _resolve_user_id(cursor, user_id: Any) -> Optional[int]:
    """
    Resolve a caller identity to the numeric users.id.

    The identity travels as the public users.user_id string, a numeric id is
    accepted as well. None is returned when the identity is unknown.
    """
    if user_id is None:
        return None

    candidate = str(user_id).strip()
    if not candidate:
        return None

    cursor.execute(f"""
        SELECT id FROM {DB_SCHEMA}.users
        WHERE user_id = %s OR id::text = %s
        LIMIT 1
    """, (candidate, candidate))
    row = cursor.fetchone()
    return row["id"] if row else None


def _format_bytes(size_bytes: Any) -> str:
    """
    Format a byte count as a readable size string such as "42.5 MB".
    """
    try:
        value = float(size_bytes or 0)
    except (TypeError, ValueError):
        return "0 bytes"

    if value < 1024:
        return f"{int(value)} bytes"

    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}"

    return f"{value:.1f} TB"


def _format_uptime(seconds: Any) -> str:
    """
    Format a duration in seconds as a readable uptime string.
    """
    try:
        total = int(float(seconds or 0))
    except (TypeError, ValueError):
        total = 0

    if total <= 0:
        return "0 minutes"

    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)

    parts = []
    if days:
        parts.append(f"{days} day" + ("s" if days != 1 else ""))
    if hours:
        parts.append(f"{hours} hour" + ("s" if hours != 1 else ""))
    if minutes:
        parts.append(f"{minutes} minute" + ("s" if minutes != 1 else ""))
    if not parts:
        parts.append(f"{secs} second" + ("s" if secs != 1 else ""))

    return ", ".join(parts)


def _iso(value: Any) -> str:
    """
    Format a timestamp as an ISO string, an empty string when it is missing.
    """
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _positive_int(value: Any, default: int, maximum: int) -> int:
    """
    Normalise a limit or offset argument.
    """
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default

    if number < 0:
        return 0
    return min(number, maximum)


def _extract_ip_address(meta_data: Any) -> str:
    """
    Read the client address from the activity metadata.

    The activity table has no address column, the address is kept inside the
    metadata when the client provided one. An empty string is returned when
    the activity carries no address.
    """
    if isinstance(meta_data, str):
        try:
            meta_data = json.loads(meta_data)
        except (TypeError, ValueError):
            return ""

    if not isinstance(meta_data, dict):
        return ""

    for key in ("ip_address", "ipAddress", "ip", "client_ip", "remote_address"):
        value = meta_data.get(key)
        if value:
            return str(value)

    return ""


def _activity_details(title: Any, description: Any) -> str:
    """
    Build the detail line of an activity from its title and description.
    """
    parts = []
    for value in (title, description):
        if value is None:
            continue
        text = str(value).strip()
        if text:
            parts.append(text)

    return " - ".join(parts)


def _table_count_query(table_names: List[str]):
    """
    Build a query that counts the rows of every table in a single round trip.
    """
    selects = []
    for index, table_name in enumerate(table_names):
        selects.append(sql.SQL("(SELECT COUNT(*) FROM {}.{}) AS {}").format(
            sql.Identifier(DB_SCHEMA),
            sql.Identifier(table_name),
            sql.Identifier(f"row_count_{index}")
        ))

    return sql.SQL("SELECT " + ", ".join(["{}"] * len(table_names))).format(*selects)


# ==============================================================================
# MENTORSHIP REQUEST FUNCTIONS
# ==============================================================================

def get_mentorship_requests(user_id: str, status: str = "", limit: int = 50,
                             offset: int = 0) -> Dict[str, Any]:
    """
    Get the mentorship requests that involve the caller.

    The caller receives the requests they sent and the requests they received.
    The role of an entry is "mentor" when the caller is the mentor of the
    request and "mentee" otherwise.
    """
    normalized_status = str(status or "").strip().lower()
    if normalized_status and normalized_status not in MENTORSHIP_STATUSES:
        return {
            "success": False,
            "error": f"Invalid status '{status}'. Valid statuses are: "
                     f"{', '.join(MENTORSHIP_STATUSES)}"
        }

    limit = _positive_int(limit, 50, 500)
    offset = _positive_int(offset, 0, 10_000_000)

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": "User not found"}

        params = [caller_id, caller_id]
        status_clause = ""
        if normalized_status:
            status_clause = " AND mr.status = %s"
            params.append(normalized_status)

        cursor.execute(f"""
            SELECT mr.request_id, mr.mentor_id, mr.mentee_id, mr.status,
                   mr.topic, mr.goals, mr.preferred_schedule, mr.message,
                   mr.response_message, mr.requested_at, mr.responded_at,
                   mr.completed_at, mr.id AS row_id,
                   mentor.username AS mentor_name, mentor.user_id AS mentor_handle,
                   mentee.username AS mentee_name, mentee.user_id AS mentee_handle
            FROM {DB_SCHEMA}.mentorship_requests mr
            JOIN {DB_SCHEMA}.users mentor ON mentor.id = mr.mentor_id
            JOIN {DB_SCHEMA}.users mentee ON mentee.id = mr.mentee_id
            WHERE (mr.mentor_id = %s OR mr.mentee_id = %s){status_clause}
            ORDER BY mr.requested_at DESC NULLS LAST, mr.id DESC
            LIMIT %s OFFSET %s
        """, (*params, limit, offset))
        rows = cursor.fetchall()

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM {DB_SCHEMA}.mentorship_requests mr
            WHERE (mr.mentor_id = %s OR mr.mentee_id = %s){status_clause}
        """, params)
        total = cursor.fetchone()["total"]

        requests = []
        for row in rows:
            requests.append({
                "request_id": row["request_id"],
                "mentor_id": row["mentor_id"],
                "mentee_id": row["mentee_id"],
                "role": "mentor" if row["mentor_id"] == caller_id else "mentee",
                "status": row["status"] or "",
                "topic": row["topic"] or "",
                "goals": row["goals"] or "",
                "preferred_schedule": row["preferred_schedule"] or "",
                "message": row["message"] or "",
                "response_message": row["response_message"] or "",
                "requested_at": _iso(row["requested_at"]),
                "responded_at": _iso(row["responded_at"]),
                "completed_at": _iso(row["completed_at"]),
                # The request table has no created_at column, the moment the
                # request was sent is the requested_at value.
                "created_at": _iso(row["requested_at"]),
                "mentor_name": row["mentor_name"] or "",
                "mentee_name": row["mentee_name"] or "",
                "mentor_username": row["mentor_handle"] or "",
                "mentee_username": row["mentee_handle"] or "",
            })

        conn.commit()

        return {
            "success": True,
            "data": requests,
            "requests": requests,
            "total": total
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error getting mentorship requests: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def cancel_mentorship_request(user_id: str, request_id: str) -> Dict[str, Any]:
    """
    Cancel a mentorship request that the caller sent.

    Only the mentee of a pending request may cancel it. A mentor cannot
    cancel the request of a mentee and nobody can cancel a request that
    belongs to somebody else.
    """
    if request_id is None or not str(request_id).strip():
        return {"success": False, "error": "request_id is required"}

    identifier = str(request_id).strip()

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT id, request_id, mentor_id, mentee_id, status
            FROM {DB_SCHEMA}.mentorship_requests
            WHERE request_id = %s OR id::text = %s
            LIMIT 1
        """, (identifier, identifier))
        request = cursor.fetchone()

        if request is None:
            return {"success": False, "error": "Mentorship request not found"}

        if request["mentee_id"] != caller_id:
            return {
                "success": False,
                "error": "Only the mentee who sent the request can cancel it"
            }

        if request["status"] != "pending":
            return {
                "success": False,
                "error": "Mentorship request cannot be cancelled because its "
                         f"status is '{request['status']}'"
            }

        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.mentorship_requests
            SET status = 'cancelled', responded_at = CURRENT_TIMESTAMP
            WHERE id = %s
            RETURNING request_id, status, responded_at
        """, (request["id"],))
        updated = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "request_id": updated["request_id"],
            "status": updated["status"],
            "message": "Mentorship request cancelled"
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error cancelling mentorship request: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


# ==============================================================================
# ADMINISTRATIVE FUNCTIONS
# ==============================================================================

def get_admin_database_stats(user_id: str) -> Dict[str, Any]:
    """
    Get the statistics of the database schema.

    The sizes are read from the PostgreSQL catalog, the connection count from
    pg_stat_activity and the uptime from the moment the server started.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT
                COALESCE(SUM(pg_total_relation_size(c.oid)), 0) AS schema_bytes,
                COUNT(*) AS total_tables
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s AND c.relkind = 'r'
        """, (DB_SCHEMA,))
        schema_row = cursor.fetchone()

        cursor.execute(f"""
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = %s AND table_type = 'BASE TABLE'
            ORDER BY table_name
        """, (DB_SCHEMA,))
        table_names = [row["table_name"] for row in cursor.fetchall()]

        total_rows = 0
        if table_names:
            cursor.execute(_table_count_query(table_names))
            counts = cursor.fetchone()
            total_rows = sum(
                value for value in counts.values() if isinstance(value, int)
            )

        cursor.execute("""
            SELECT COUNT(*) AS active_connections
            FROM pg_stat_activity
            WHERE datname = current_database()
        """)
        connection_row = cursor.fetchone()

        uptime_seconds = 0
        try:
            cursor.execute("""
                SELECT EXTRACT(EPOCH FROM (NOW() - pg_postmaster_start_time()))
                       AS uptime_seconds
            """)
            uptime_row = cursor.fetchone()
            uptime_seconds = float(uptime_row["uptime_seconds"] or 0)
        except Exception as uptime_error:
            logger.warning(f"Unable to read the database uptime: {uptime_error}")

        stats = {
            "totalSize": _format_bytes(schema_row["schema_bytes"]),
            "totalTables": int(schema_row["total_tables"] or 0),
            "totalRows": int(total_rows or 0),
            "activeConnections": int(connection_row["active_connections"] or 0),
            "avgQueryTime": 0,
            "uptime": _format_uptime(uptime_seconds)
        }

        conn.commit()

        return {
            "success": True,
            "data": stats,
            "stats": stats
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error getting database stats: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_admin_table_info(user_id: str, limit: int = 50,
                         offset: int = 0) -> Dict[str, Any]:
    """
    Get one entry per table of the schema.

    Every entry carries the table name, the number of rows, the readable size
    of the table, the number of indexes and the moment the table was last
    changed.
    """
    limit = _positive_int(limit, 50, 500)
    offset = _positive_int(offset, 0, 10_000_000)

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM information_schema.tables
            WHERE table_schema = %s AND table_type = 'BASE TABLE'
        """, (DB_SCHEMA,))
        total = cursor.fetchone()["total"]

        cursor.execute(f"""
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = %s AND table_type = 'BASE TABLE'
            ORDER BY table_name
            LIMIT %s OFFSET %s
        """, (DB_SCHEMA, limit, offset))
        table_names = [row["table_name"] for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT table_name, column_name FROM information_schema.columns
            WHERE table_schema = %s AND column_name IN ('updated_at', 'created_at')
        """, (DB_SCHEMA,))
        timestamp_columns: Dict[str, set] = {}
        for row in cursor.fetchall():
            timestamp_columns.setdefault(row["table_name"], set()).add(
                row["column_name"]
            )

        row_counts: Dict[str, int] = {}
        if table_names:
            cursor.execute(_table_count_query(table_names))
            counts = cursor.fetchone()
            for index, table_name in enumerate(table_names):
                row_counts[table_name] = int(counts[f"row_count_{index}"] or 0)

        tables = []
        for table_name in table_names:
            cursor.execute(f"""
                SELECT pg_total_relation_size(%s::regclass) AS size_bytes
            """, (f"{DB_SCHEMA}.{table_name}",))
            size_row = cursor.fetchone()

            cursor.execute("""
                SELECT COUNT(*) AS index_count FROM pg_indexes
                WHERE schemaname = %s AND tablename = %s
            """, (DB_SCHEMA, table_name))
            index_row = cursor.fetchone()

            columns = timestamp_columns.get(table_name, set())
            if "updated_at" in columns:
                timestamp_column = "updated_at"
            elif "created_at" in columns:
                timestamp_column = "created_at"
            else:
                timestamp_column = ""

            last_modified = ""
            if timestamp_column:
                cursor.execute(sql.SQL("SELECT MAX({}) AS value FROM {}.{}").format(
                    sql.Identifier(timestamp_column),
                    sql.Identifier(DB_SCHEMA),
                    sql.Identifier(table_name)
                ))
                modified_row = cursor.fetchone()
                last_modified = _iso(
                    modified_row["value"] if modified_row else None
                )

            tables.append({
                "tableName": table_name,
                "rows": row_counts.get(table_name, 0),
                "size": _format_bytes(
                    size_row["size_bytes"] if size_row else 0
                ),
                "indexes": int(index_row["index_count"] or 0),
                "lastModified": last_modified
            })

        conn.commit()

        return {
            "success": True,
            "data": tables,
            "tables": tables,
            "total": int(total or 0)
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error getting table info: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_admin_user_activity_log(user_id: str, limit: int = 100,
                                 date_range: str = "week") -> Dict[str, Any]:
    """
    Get the activity log of the users.

    The date range accepts day, week, month and year, an empty value applies
    no filter at all.
    """
    limit = _positive_int(limit, 100, 1000)

    period = str(date_range or "").strip().lower()
    interval = DATE_RANGES.get(period)

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": "User not found"}

        date_clause = ""
        params: List[Any] = []
        if interval:
            date_clause = " AND a.created_at >= NOW() - INTERVAL %s"
            params.append(interval)

        cursor.execute(f"""
            SELECT u.user_id, u.username, a.activity_type, a.title,
                   a.description, a.meta_data, a.created_at
            FROM {DB_SCHEMA}.user_activities a
            JOIN {DB_SCHEMA}.users u ON u.id = a.user_id
            WHERE TRUE{date_clause}
            ORDER BY a.created_at DESC, a.id DESC
            LIMIT %s
        """, (*params, limit))
        rows = cursor.fetchall()

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM {DB_SCHEMA}.user_activities a
            WHERE TRUE{date_clause}
        """, params)
        total = cursor.fetchone()["total"]

        activities = []
        for row in rows:
            activities.append({
                "userId": row["user_id"] or "",
                "username": row["username"] or "",
                "action": row["activity_type"] or "",
                "details": _activity_details(row["title"], row["description"]),
                "timestamp": _iso(row["created_at"]),
                "ipAddress": _extract_ip_address(row["meta_data"])
            })

        conn.commit()

        return {
            "success": True,
            "data": activities,
            "activities": activities,
            "total": int(total or 0)
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error getting user activity log: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_admin_user_activity_stats(user_id: str) -> Dict[str, Any]:
    """
    Get the activity statistics of the users.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT COUNT(*) AS total_users
            FROM {DB_SCHEMA}.users
            WHERE COALESCE(is_deleted, FALSE) = FALSE
        """)
        total_users = cursor.fetchone()["total_users"]

        cursor.execute(f"""
            SELECT COUNT(DISTINCT u.id) AS active_users
            FROM {DB_SCHEMA}.users u
            LEFT JOIN {DB_SCHEMA}.user_activities a
                   ON a.user_id = u.id
                  AND a.created_at >= NOW() - INTERVAL '7 days'
            WHERE COALESCE(u.is_deleted, FALSE) = FALSE
              AND (u.last_login_at >= NOW() - INTERVAL '7 days'
                   OR a.id IS NOT NULL)
        """)
        active_users = cursor.fetchone()["active_users"]

        cursor.execute(f"""
            SELECT COUNT(*) AS new_users_today
            FROM {DB_SCHEMA}.users
            WHERE COALESCE(is_deleted, FALSE) = FALSE
              AND created_at >= date_trunc('day', NOW())
        """)
        new_users_today = cursor.fetchone()["new_users_today"]

        cursor.execute(f"""
            SELECT COUNT(*) AS new_users_this_week
            FROM {DB_SCHEMA}.users
            WHERE COALESCE(is_deleted, FALSE) = FALSE
              AND created_at >= date_trunc('week', NOW())
        """)
        new_users_this_week = cursor.fetchone()["new_users_this_week"]

        cursor.execute(f"""
            SELECT COALESCE(ROUND(AVG(duration_seconds))::int, 0) AS avg_duration
            FROM {DB_SCHEMA}.user_activities
            WHERE duration_seconds > 0
        """)
        avg_duration = cursor.fetchone()["avg_duration"]

        cursor.execute(f"""
            SELECT u.user_id, u.username, COUNT(*) AS actions_count,
                   MAX(a.created_at) AS last_active
            FROM {DB_SCHEMA}.user_activities a
            JOIN {DB_SCHEMA}.users u ON u.id = a.user_id
            GROUP BY u.user_id, u.username
            ORDER BY actions_count DESC, last_active DESC
            LIMIT 10
        """)
        top_active_users = [
            {
                "userId": row["user_id"] or "",
                "username": row["username"] or "",
                "actionsCount": int(row["actions_count"] or 0),
                "lastActive": _iso(row["last_active"])
            }
            for row in cursor.fetchall()
        ]

        cursor.execute(f"""
            SELECT COALESCE(NULLIF(admin_role, ''), 'student') AS role,
                   COUNT(*) AS role_count
            FROM {DB_SCHEMA}.users
            WHERE COALESCE(is_deleted, FALSE) = FALSE
            GROUP BY COALESCE(NULLIF(admin_role, ''), 'student')
            ORDER BY role_count DESC, role
        """)
        users_by_role = [
            {
                "role": row["role"] or "student",
                "count": int(row["role_count"] or 0)
            }
            for row in cursor.fetchall()
        ]

        cursor.execute(f"""
            SELECT EXTRACT(HOUR FROM created_at)::int AS hour,
                   COUNT(*) AS activity_count
            FROM {DB_SCHEMA}.user_activities
            WHERE created_at >= NOW() - INTERVAL '24 hours'
            GROUP BY EXTRACT(HOUR FROM created_at)::int
        """)
        hourly_counts = {
            int(row["hour"]): int(row["activity_count"])
            for row in cursor.fetchall()
        }
        activity_by_hour = [
            {"hour": hour, "count": hourly_counts.get(hour, 0)}
            for hour in range(24)
        ]

        stats = {
            "totalUsers": int(total_users or 0),
            "activeUsers": int(active_users or 0),
            "newUsersToday": int(new_users_today or 0),
            "newUsersThisWeek": int(new_users_this_week or 0),
            "avgSessionDuration": int(avg_duration or 0),
            "topActiveUsers": top_active_users,
            "usersByRole": users_by_role,
            "activityByHour": activity_by_hour
        }

        conn.commit()

        return {
            "success": True,
            "data": stats,
            "stats": stats
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error getting user activity stats: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()
