#!/usr/bin/env python3
"""
Peer Review and Moderation Gap Store Module

Read access to the peer review and the content moderation data that the
community views depend on:

- the peer review feedback that involves the signed in user
- the peer review statistics of the signed in user
- the content reports that the moderators have to handle
- the history of the moderation actions

Every function returns a dictionary. A successful call carries "success": True
together with the payload, a failing call carries "success": False and a
human readable "error". The functions never raise.
"""

import os
import sys
from datetime import date, datetime
from typing import Any, Dict, List, Optional

# Keep the backend directory importable so that the module works both as a
# top level module, the way the Jaclang engine loads it, and as a package
# member.
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(BACKEND_DIR)
for _import_path in (BACKEND_DIR, REPO_ROOT):
    if _import_path not in sys.path:
        sys.path.insert(0, _import_path)

from logger_config import logger
from psycopg2 import extras

from database import get_db_connection

# Database schema configuration
DB_SCHEMA = os.getenv("DB_SCHEMA", "jeseci_academy")

# The moderation statuses that the report list accepts as a filter.
MODERATION_STATUSES = ("pending", "in_review", "resolved")

# The number of reviewers that the statistics report.
TOP_REVIEWERS_LIMIT = 5


# ==============================================================================
# HELPERS
# ==============================================================================

def _resolve_numeric_user_id(cursor, user_id: Any) -> Optional[int]:
    """
    Resolve the caller identifier to the numeric users.id.

    The walkers hand over the users.user_id value taken from the JWT, which is
    a string. The store tables reference the numeric primary key, so the
    string is resolved here. None is returned when no user matches.

    Args:
        cursor: Database cursor that is already open.
        user_id: The identifier of the caller, as a string or a number.

    Returns:
        The numeric users.id, or None when the caller does not exist.
    """
    if user_id is None or not str(user_id).strip():
        return None

    cursor.execute(f"""
        SELECT id FROM {DB_SCHEMA}.users
        WHERE (user_id = %s::text OR id::text = %s::text)
        LIMIT 1
    """, (str(user_id), str(user_id)))
    row = cursor.fetchone()
    return row["id"] if row else None


def _safe_int(value: Any) -> int:
    """
    Convert a value into a number.

    The frontend expects numbers for the content identifiers, but the columns
    behind them hold free text. A value that is not a number becomes 0.
    """
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def _iso_timestamp(value: Any) -> Optional[str]:
    """
    Return the ISO 8601 representation of a timestamp.

    The frontend reads the timestamps as strings, so the datetime objects that
    the database returns are converted before they are reported.
    """
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _clean_text(value: Any) -> str:
    """Return the text of a nullable column as an empty string when it is unset."""
    if value is None:
        return ""
    return str(value)


def _normalize_limit(value: Any, default: int = 50) -> int:
    """Return a usable limit, never a negative one."""
    try:
        limit = int(value)
    except (TypeError, ValueError):
        return default
    return max(limit, 0)


def _normalize_offset(value: Any) -> int:
    """Return a usable offset, never a negative one."""
    try:
        offset = int(value)
    except (TypeError, ValueError):
        return 0
    return max(offset, 0)


# ==============================================================================
# PEER REVIEW
# ==============================================================================

def get_my_peer_review_feedback(user_id: str) -> Dict[str, Any]:
    """
    Get the peer review feedback that involves the caller.

    The result holds the feedback the caller wrote for other people and the
    feedback other people wrote for the submissions of the caller.

    Args:
        user_id: Identifier of the caller, the users.user_id from the JWT.

    Returns:
        A dictionary with "success": True, the rows under "data" and
        "feedback", and the number of rows under "total".
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        numeric_id = _resolve_numeric_user_id(cursor, user_id)
        if numeric_id is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT
                f.feedback_id,
                f.assignment_id,
                f.submission_id,
                f.reviewer_id,
                f.overall_rating,
                f.strengths,
                f.improvements,
                f.comments,
                f.is_approved,
                f.author_response,
                f.feedback_upvotes,
                u.username,
                up.avatar_url,
                f.created_at
            FROM {DB_SCHEMA}.peer_review_feedback f
            JOIN {DB_SCHEMA}.peer_review_assignments a
                ON a.assignment_id = f.assignment_id
            JOIN {DB_SCHEMA}.peer_review_submissions s
                ON s.submission_id = f.submission_id
            JOIN {DB_SCHEMA}.users u
                ON u.id = f.reviewer_id
            LEFT JOIN {DB_SCHEMA}.user_profile up
                ON up.user_id = u.id
            WHERE (f.reviewer_id = %s OR s.user_id = %s)
            ORDER BY f.created_at DESC, f.id DESC
        """, (numeric_id, numeric_id))

        feedback = []
        for row in cursor.fetchall():
            entry = dict(row)
            entry["created_at"] = _iso_timestamp(entry.get("created_at"))
            feedback.append(entry)

        conn.commit()
        return {
            "success": True,
            "data": feedback,
            "feedback": feedback,
            "total": len(feedback)
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error fetching peer review feedback: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_peer_review_stats(user_id: str) -> Dict[str, Any]:
    """
    Get the peer review statistics of the caller.

    The statistics cover the submissions, the pending assignments, the ratings
    and the reviews of the caller. The top reviewers are the people who
    reviewed the submissions of the caller the most.

    Args:
        user_id: Identifier of the caller, the users.user_id from the JWT.

    Returns:
        A dictionary with "success": True and the statistics under "data" and
        "stats".
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        numeric_id = _resolve_numeric_user_id(cursor, user_id)
        if numeric_id is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM {DB_SCHEMA}.peer_review_submissions
            WHERE user_id = %s
        """, (numeric_id,))
        total_submissions = cursor.fetchone()["total"]

        # An assignment is pending while it is neither completed nor declined.
        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM {DB_SCHEMA}.peer_review_assignments
            WHERE reviewer_id = %s
              AND status NOT IN ('completed', 'declined')
        """, (numeric_id,))
        pending_reviews = cursor.fetchone()["total"]

        cursor.execute(f"""
            SELECT COALESCE(ROUND(AVG(f.overall_rating)::numeric, 2), 0) AS average_rating
            FROM {DB_SCHEMA}.peer_review_feedback f
            JOIN {DB_SCHEMA}.peer_review_submissions s
                ON s.submission_id = f.submission_id
            WHERE s.user_id = %s
              AND f.overall_rating IS NOT NULL
        """, (numeric_id,))
        average_rating = float(cursor.fetchone()["average_rating"] or 0)

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM {DB_SCHEMA}.peer_review_feedback
            WHERE reviewer_id = %s
        """, (numeric_id,))
        reviews_given = cursor.fetchone()["total"]

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM {DB_SCHEMA}.peer_review_feedback f
            JOIN {DB_SCHEMA}.peer_review_submissions s
                ON s.submission_id = f.submission_id
            WHERE s.user_id = %s
        """, (numeric_id,))
        reviews_received = cursor.fetchone()["total"]

        cursor.execute(f"""
            SELECT
                u.username AS username,
                COUNT(*) AS reviews_count,
                COALESCE(ROUND(AVG(f.overall_rating)::numeric, 2), 0) AS average_rating
            FROM {DB_SCHEMA}.peer_review_feedback f
            JOIN {DB_SCHEMA}.peer_review_submissions s
                ON s.submission_id = f.submission_id
            JOIN {DB_SCHEMA}.users u
                ON u.id = f.reviewer_id
            WHERE s.user_id = %s
            GROUP BY u.id, u.username
            ORDER BY reviews_count DESC, average_rating DESC, u.username ASC
            LIMIT %s
        """, (numeric_id, TOP_REVIEWERS_LIMIT))

        top_reviewers = []
        for row in cursor.fetchall():
            top_reviewers.append({
                "username": row["username"],
                "reviewsCount": row["reviews_count"],
                "averageRating": float(row["average_rating"] or 0)
            })

        stats = {
            "totalSubmissions": total_submissions,
            "pendingReviews": pending_reviews,
            "averageRating": average_rating,
            "reviewsGiven": reviews_given,
            "reviewsReceived": reviews_received,
            "topReviewers": top_reviewers
        }

        conn.commit()
        return {
            "success": True,
            "data": stats,
            "stats": stats
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error fetching peer review statistics: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


# ==============================================================================
# MODERATION
# ==============================================================================

def get_moderation_reports(user_id: str, status: str = "", limit: int = 50,
                           offset: int = 0) -> Dict[str, Any]:
    """
    Get the content reports that the moderators have to handle.

    Every report carries the reporter, the author of the reported content and
    the state of the report in the moderation queue.

    Args:
        user_id: Identifier of the caller, the users.user_id from the JWT.
        status: Moderation status to filter on, one of "pending", "in_review"
            and "resolved". An empty value returns every report.
        limit: Maximum number of reports to return.
        offset: Number of reports to skip.

    Returns:
        A dictionary with "success": True, the rows under "data" and
        "reports", and the number of matching reports under "total".
    """
    if user_id is None or not str(user_id).strip():
        return {"success": False, "error": "user_id is required"}

    status_filter = str(status).strip().lower() if status else ""
    if status_filter and status_filter not in MODERATION_STATUSES:
        return {
            "success": False,
            "error": f"Invalid status. Must be one of: {', '.join(MODERATION_STATUSES)}"
        }

    limit = _normalize_limit(limit)
    offset = _normalize_offset(offset)

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        numeric_id = _resolve_numeric_user_id(cursor, user_id)
        if numeric_id is None:
            return {"success": False, "error": "User not found"}

        # The queue holds the state of the report, the report itself keeps the
        # state when it was never queued.
        queue_join = f"""
            LEFT JOIN LATERAL (
                SELECT mq.status, mq.priority
                FROM {DB_SCHEMA}.moderation_queue mq
                WHERE mq.report_id = cr.id
                ORDER BY mq.submitted_at DESC, mq.id DESC
                LIMIT 1
            ) queue ON TRUE
        """

        # The reported content is stored by type, so the author is looked up in
        # the table that holds that kind of content.
        author_join = f"""
            LEFT JOIN {DB_SCHEMA}.users author ON author.id = COALESCE(
                (SELECT fp.user_id FROM {DB_SCHEMA}.forum_posts fp
                 WHERE cr.content_type = 'forum_post'
                   AND (fp.post_id = cr.content_id OR fp.id::text = cr.content_id)
                 LIMIT 1),
                (SELECT ft.user_id FROM {DB_SCHEMA}.forum_threads ft
                 WHERE cr.content_type = 'forum_thread'
                   AND (ft.thread_id = cr.content_id OR ft.id::text = cr.content_id)
                 LIMIT 1),
                (SELECT cc.user_id FROM {DB_SCHEMA}.content_comments cc
                 WHERE cr.content_type = 'content_comment'
                   AND (cc.comment_id = cr.content_id OR cc.id::text = cr.content_id)
                 LIMIT 1),
                (SELECT sn.author_id FROM {DB_SCHEMA}.study_group_notes sn
                 WHERE cr.content_type = 'study_group_note'
                   AND (sn.note_id = cr.content_id OR sn.id::text = cr.content_id)
                 LIMIT 1),
                (SELECT sm.user_id FROM {DB_SCHEMA}.study_group_messages sm
                 WHERE cr.content_type = 'study_group_message'
                   AND (sm.message_id = cr.content_id OR sm.id::text = cr.content_id)
                 LIMIT 1)
            )
        """

        from_clause = f"""
            FROM {DB_SCHEMA}.content_reports cr
            JOIN {DB_SCHEMA}.users reporter ON reporter.id = cr.reporter_id
            {queue_join}
            {author_join}
        """

        where_clause = ""
        count_params: List[Any] = []
        if status_filter:
            where_clause = """
                WHERE COALESCE(queue.status, cr.status, 'pending') = %s
            """
            count_params.append(status_filter)

        cursor.execute(
            f"""
            SELECT COUNT(*) AS total
            {from_clause}
            {where_clause}
            """,
            tuple(count_params)
        )
        total = cursor.fetchone()["total"]

        cursor.execute(
            f"""
            SELECT
                cr.id AS id,
                cr.report_id AS report_public_id,
                cr.reporter_id AS reporter_id,
                reporter.username AS reporter_username,
                cr.content_type AS content_type,
                cr.content_id AS content_id,
                cr.report_reason AS report_reason,
                cr.additional_info AS additional_info,
                cr.reported_at AS reported_at,
                cr.reviewed_at AS reviewed_at,
                COALESCE(queue.status, cr.status, 'pending') AS status,
                COALESCE(queue.priority, cr.priority, 'normal') AS priority,
                author.id AS content_author_id,
                author.username AS content_author_username
            {from_clause}
            {where_clause}
            ORDER BY cr.reported_at DESC, cr.id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(count_params) + (limit, offset)
        )

        reports = []
        for row in cursor.fetchall():
            entry = dict(row)
            author_id = entry.get("content_author_id")
            reported_at = entry.get("reported_at")
            reviewed_at = entry.get("reviewed_at")
            reports.append({
                "id": _safe_int(entry.get("id")),
                "reporterId": _safe_int(entry.get("reporter_id")),
                "reporterUsername": _clean_text(entry.get("reporter_username")),
                "contentType": _clean_text(entry.get("content_type")),
                "contentId": _safe_int(entry.get("content_id")),
                "contentAuthorId": _safe_int(author_id),
                "contentAuthorUsername": _clean_text(entry.get("content_author_username")),
                "reason": _clean_text(entry.get("report_reason")),
                "description": _clean_text(entry.get("additional_info")),
                "status": _clean_text(entry.get("status")),
                "priority": _clean_text(entry.get("priority")),
                "createdAt": _iso_timestamp(reported_at),
                "updatedAt": _iso_timestamp(reviewed_at or reported_at)
            })

        conn.commit()
        return {
            "success": True,
            "data": reports,
            "reports": reports,
            "total": total
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error fetching moderation reports: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_moderation_actions(user_id: str, limit: int = 50,
                            offset: int = 0) -> Dict[str, Any]:
    """
    Get the history of the moderation actions.

    Every action carries the moderator that took it, the report it belongs to
    and the number of days the action stayed in effect.

    Args:
        user_id: Identifier of the caller, the users.user_id from the JWT.
        limit: Maximum number of actions to return.
        offset: Number of actions to skip.

    Returns:
        A dictionary with "success": True, the rows under "data" and
        "actions", and the number of actions under "total".
    """
    if user_id is None or not str(user_id).strip():
        return {"success": False, "error": "user_id is required"}

    limit = _normalize_limit(limit)
    offset = _normalize_offset(offset)

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        numeric_id = _resolve_numeric_user_id(cursor, user_id)
        if numeric_id is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT
                ma.id AS id,
                ma.action_id AS action_id,
                ma.moderator_id AS moderator_id,
                mu.username AS moderator_username,
                ma.content_id AS content_id,
                ma.content_type AS content_type,
                ma.action_type AS action_type,
                ma.reason AS reason,
                ma.notes AS notes,
                ma.is_reversed AS is_reversed,
                ma.created_at AS created_at,
                ma.reversed_at AS reversed_at,
                COALESCE(
                    (SELECT mq.report_id FROM {DB_SCHEMA}.moderation_queue mq
                     WHERE mq.content_id = ma.content_id
                       AND mq.content_type = ma.content_type
                     ORDER BY mq.submitted_at DESC, mq.id DESC
                     LIMIT 1),
                    (SELECT cr.id FROM {DB_SCHEMA}.content_reports cr
                     WHERE cr.content_id = ma.content_id
                       AND cr.content_type = ma.content_type
                     ORDER BY cr.reported_at DESC, cr.id DESC
                     LIMIT 1)
                ) AS report_id
            FROM {DB_SCHEMA}.moderation_actions ma
            JOIN {DB_SCHEMA}.users mu ON mu.id = ma.moderator_id
            ORDER BY ma.created_at DESC, ma.id DESC
        """)

        rows = cursor.fetchall()

        cursor.execute(f"""
            SELECT COUNT(*) AS total
            FROM {DB_SCHEMA}.moderation_actions
        """)
        total = cursor.fetchone()["total"]

        actions = []
        for row in rows:
            entry = dict(row)
            created_at = entry.get("created_at")
            reversed_at = entry.get("reversed_at")
            duration = None
            if created_at is not None and reversed_at is not None:
                # The action stayed in effect from the moment it was taken
                # until the moment it was reversed.
                duration = (reversed_at - created_at).days
            actions.append({
                "id": str(entry.get("id")),
                "action_id": _clean_text(entry.get("action_id")),
                "moderator_id": _safe_int(entry.get("moderator_id")),
                "moderator_username": _clean_text(entry.get("moderator_username")),
                "content_id": _clean_text(entry.get("content_id")),
                "content_type": _clean_text(entry.get("content_type")),
                "action_type": _clean_text(entry.get("action_type")),
                "reason": _clean_text(entry.get("reason")),
                "notes": _clean_text(entry.get("notes")),
                "is_reversed": bool(entry.get("is_reversed")),
                "report_id": entry.get("report_id"),
                "duration": duration,
                "created_at": _iso_timestamp(created_at)
            })

        conn.commit()
        return {
            "success": True,
            "data": actions,
            "actions": actions,
            "total": total
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error fetching moderation actions: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()
