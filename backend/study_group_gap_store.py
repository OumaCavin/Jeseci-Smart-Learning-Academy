#!/usr/bin/env python3
"""
Study Group Gap Store Module

This module implements the study group collaboration features that the
frontend expects but that the backend does not expose yet:

- Event attendance for the scheduled study group events
- Goal completion for the study group goals
- Shareable invitation links for a study group
- Membership administration, removing a member and changing a role

The walkers pass the identifier of the caller as it arrives from the request
context. That identifier is the public user id, so every function resolves it
to the numeric users.id before it touches the database.

Every function returns a dict. A successful call carries "success": True and
the payload of the feature, a failed call carries "success": False and a
human readable error.
"""

import os
import sys
import uuid
import secrets
from typing import Any, Dict, Optional

# Ensure proper path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from logger_config import logger
import psycopg2
from psycopg2 import extras

# Database configuration
DB_SCHEMA = os.getenv("DB_SCHEMA", "jeseci_academy")

# The roles that may administer a study group.
ADMIN_ROLES = ("owner", "admin")

# The roles that the role update function is allowed to set. The owner role is
# managed by the group creation and is not assignable.
ASSIGNABLE_ROLES = ("admin", "member")

# The number of days that an invitation link stays valid.
INVITE_LIFETIME_DAYS = 7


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


def generate_id(prefix: str = "") -> str:
    """Generate a unique ID with optional prefix"""
    unique_id = str(uuid.uuid4().hex[:12])
    return f"{prefix}_{unique_id}" if prefix else unique_id


# ==============================================================================
# HELPERS
# ==============================================================================


def _resolve_user_id(cursor, user_id) -> Optional[int]:
    """
    Resolve a user identifier to the numeric users.id.

    The walkers hand over the identifier that the request context holds, which
    is the users.user_id value. A numeric identifier is accepted as well, so
    the functions work with either form.

    Args:
        cursor: An open database cursor.
        user_id: The identifier of the user.

    Returns:
        The numeric users.id, or None when the identifier does not resolve.
    """
    if user_id is None:
        return None

    identifier = str(user_id).strip()
    if not identifier:
        return None

    cursor.execute(f"""
        SELECT id FROM {DB_SCHEMA}.users WHERE user_id = %s LIMIT 1
    """, (identifier,))
    row = cursor.fetchone()

    if row is None:
        cursor.execute(f"""
            SELECT id FROM {DB_SCHEMA}.users WHERE id::text = %s LIMIT 1
        """, (identifier,))
        row = cursor.fetchone()

    if row is None:
        return None

    return int(row["id"])


def _get_active_group(cursor, group_id: str):
    """Return the group when it exists and is active."""
    cursor.execute(f"""
        SELECT group_id, created_by FROM {DB_SCHEMA}.study_groups
        WHERE group_id = %s AND is_active = TRUE AND is_deleted = FALSE
    """, (group_id,))

    return cursor.fetchone()


def _get_membership(cursor, group_id: str, user_id: int):
    """Return the membership of a user in a group."""
    cursor.execute(f"""
        SELECT membership_id, role FROM {DB_SCHEMA}.study_group_members
        WHERE group_id = %s AND user_id = %s
    """, (group_id, user_id))

    return cursor.fetchone()


def _count_attendees(cursor, event_id: str, group_id: str) -> int:
    """Return the number of attendees of an event."""
    cursor.execute(f"""
        SELECT COUNT(*) AS total FROM {DB_SCHEMA}.study_group_event_attendees
        WHERE event_id = %s AND group_id = %s
    """, (event_id, group_id))

    return int(cursor.fetchone()["total"])


def _is_group_admin(membership) -> bool:
    """Return True when the membership may administer the group."""
    return membership is not None and membership["role"] in ADMIN_ROLES


# ==============================================================================
# STUDY GROUP EVENTS
# ==============================================================================


def join_study_group_event(user_id: str, group_id: str,
                            event_id: str) -> Dict[str, Any]:
    """
    Register the caller as an attendee of a study group event.

    The attendee row is inserted once. Joining an event twice is not an
    error, the second call reports "already_joined": True.

    Args:
        user_id: The identifier of the caller.
        group_id: The identifier of the study group.
        event_id: The identifier of the event.

    Returns:
        The attendance state of the caller and the attendee count.
    """
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    if not event_id or not str(event_id).strip():
        return {"success": False, "error": "event_id is required"}

    group_id = str(group_id).strip()
    event_id = str(event_id).strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": f"User '{user_id}' not found"}

        if _get_active_group(cursor, group_id) is None:
            return {"success": False, "error": "Study group not found"}

        cursor.execute(f"""
            SELECT event_id FROM {DB_SCHEMA}.study_group_events
            WHERE event_id = %s AND group_id = %s
        """, (event_id, group_id))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Study group event not found"}

        if _get_membership(cursor, group_id, caller_id) is None:
            return {
                "success": False,
                "error": "Only group members can join study group events",
            }

        cursor.execute(f"""
            SELECT id FROM {DB_SCHEMA}.study_group_event_attendees
            WHERE event_id = %s AND user_id = %s
        """, (event_id, caller_id))
        already_joined = cursor.fetchone() is not None

        if not already_joined:
            cursor.execute(f"""
                INSERT INTO {DB_SCHEMA}.study_group_event_attendees
                (event_id, group_id, user_id, joined_at)
                VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
            """, (event_id, group_id, caller_id))

        attendee_count = _count_attendees(cursor, event_id, group_id)

        conn.commit()

        return {
            "success": True,
            "group_id": group_id,
            "event_id": event_id,
            "attendee_count": attendee_count,
            "already_joined": already_joined,
            "message": (
                "Already registered for this study group event"
                if already_joined
                else "Registered for the study group event successfully"
            ),
        }
    except Exception as error:
        if conn is not None:
            conn.rollback()
        logger.error(f"Error joining study group event: {error}")
        return {"success": False, "error": str(error)}
    finally:
        if conn is not None:
            conn.close()


def leave_study_group_event(user_id: str, group_id: str,
                             event_id: str) -> Dict[str, Any]:
    """
    Remove the attendee row of the caller from a study group event.

    A caller that does not attend the event is not an error, the call reports
    "was_attending": False.

    Args:
        user_id: The identifier of the caller.
        group_id: The identifier of the study group.
        event_id: The identifier of the event.

    Returns:
        The attendance state of the caller and the attendee count.
    """
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    if not event_id or not str(event_id).strip():
        return {"success": False, "error": "event_id is required"}

    group_id = str(group_id).strip()
    event_id = str(event_id).strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": f"User '{user_id}' not found"}

        if _get_active_group(cursor, group_id) is None:
            return {"success": False, "error": "Study group not found"}

        cursor.execute(f"""
            SELECT event_id FROM {DB_SCHEMA}.study_group_events
            WHERE event_id = %s AND group_id = %s
        """, (event_id, group_id))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Study group event not found"}

        cursor.execute(f"""
            DELETE FROM {DB_SCHEMA}.study_group_event_attendees
            WHERE event_id = %s AND user_id = %s
            RETURNING id
        """, (event_id, caller_id))
        was_attending = cursor.fetchone() is not None

        attendee_count = _count_attendees(cursor, event_id, group_id)

        conn.commit()

        return {
            "success": True,
            "group_id": group_id,
            "event_id": event_id,
            "attendee_count": attendee_count,
            "was_attending": was_attending,
            "message": (
                "Left the study group event successfully"
                if was_attending
                else "Not registered for this study group event"
            ),
        }
    except Exception as error:
        if conn is not None:
            conn.rollback()
        logger.error(f"Error leaving study group event: {error}")
        return {"success": False, "error": str(error)}
    finally:
        if conn is not None:
            conn.close()


# ==============================================================================
# STUDY GROUP GOALS
# ==============================================================================


def complete_study_group_goal(user_id: str, group_id: str,
                               goal_id: str) -> Dict[str, Any]:
    """
    Mark a study group goal as completed.

    A goal that is already completed is not an error, the call reports
    "already_completed": True.

    Args:
        user_id: The identifier of the caller.
        group_id: The identifier of the study group.
        goal_id: The identifier of the goal.

    Returns:
        The completion state of the goal.
    """
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    if not goal_id or not str(goal_id).strip():
        return {"success": False, "error": "goal_id is required"}

    group_id = str(group_id).strip()
    goal_id = str(goal_id).strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": f"User '{user_id}' not found"}

        cursor.execute(f"""
            SELECT goal_id, title, is_completed, completed_at
            FROM {DB_SCHEMA}.study_group_goals
            WHERE goal_id = %s AND group_id = %s
        """, (goal_id, group_id))
        goal = cursor.fetchone()
        if goal is None:
            return {"success": False, "error": "Study group goal not found"}

        if _get_membership(cursor, group_id, caller_id) is None:
            return {
                "success": False,
                "error": "Only group members can complete study group goals",
            }

        already_completed = bool(goal["is_completed"])
        completed_at = goal["completed_at"]

        if not already_completed:
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.study_group_goals
                SET is_completed = TRUE, completed_at = CURRENT_TIMESTAMP
                WHERE goal_id = %s
                RETURNING is_completed, completed_at
            """, (goal_id,))
            updated = cursor.fetchone()
            completed_at = updated["completed_at"]

        conn.commit()

        return {
            "success": True,
            "group_id": group_id,
            "goal_id": goal_id,
            "title": goal["title"],
            "is_completed": True,
            "completed_at": completed_at,
            "already_completed": already_completed,
            "message": (
                "Study group goal was already completed"
                if already_completed
                else "Study group goal completed successfully"
            ),
        }
    except Exception as error:
        if conn is not None:
            conn.rollback()
        logger.error(f"Error completing study group goal: {error}")
        return {"success": False, "error": str(error)}
    finally:
        if conn is not None:
            conn.close()


# ==============================================================================
# STUDY GROUP INVITES
# ==============================================================================


def create_study_group_invite_link(user_id: str, group_id: str,
                                    base_url: str = "") -> Dict[str, Any]:
    """
    Create a shareable invitation link for a study group.

    Only the owner or an admin of the group may create an invitation. The
    invitation expires after seven days.

    Args:
        user_id: The identifier of the caller.
        group_id: The identifier of the study group.
        base_url: The address of the frontend, it may be empty.

    Returns:
        The invitation and the link that shares it.
    """
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    group_id = str(group_id).strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": f"User '{user_id}' not found"}

        if _get_active_group(cursor, group_id) is None:
            return {"success": False, "error": "Study group not found"}

        if not _is_group_admin(_get_membership(cursor, group_id, caller_id)):
            return {
                "success": False,
                "error": "Only the group owner or an admin can create an invite link",
            }

        invite_id = generate_id("invite")
        invite_token = secrets.token_urlsafe(48)

        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_invites
            (invite_id, group_id, created_by, invite_token, expires_at, created_at)
            VALUES (%s, %s, %s, %s,
                    CURRENT_TIMESTAMP + (%s * INTERVAL '1 day'), CURRENT_TIMESTAMP)
            RETURNING invite_id, invite_token, expires_at
        """, (invite_id, group_id, caller_id, invite_token, INVITE_LIFETIME_DAYS))
        created = cursor.fetchone()

        conn.commit()

        link_base = (base_url or "").strip().rstrip("/")
        invite_link = f"{link_base}/study-groups/join?token={created['invite_token']}"

        return {
            "success": True,
            "group_id": group_id,
            "invite_id": created["invite_id"],
            "invite_token": created["invite_token"],
            "invite_link": invite_link,
            "expires_at": created["expires_at"],
            "message": "Study group invitation link created successfully",
        }
    except Exception as error:
        if conn is not None:
            conn.rollback()
        logger.error(f"Error creating study group invite link: {error}")
        return {"success": False, "error": str(error)}
    finally:
        if conn is not None:
            conn.close()


# ==============================================================================
# STUDY GROUP MEMBERSHIP
# ==============================================================================


def remove_study_group_member(user_id: str, group_id: str,
                               member_user_id: str) -> Dict[str, Any]:
    """
    Remove a member from a study group.

    Only the owner or an admin of the group may remove a member. The owner of
    the group stays and a caller cannot remove itself with this function.

    Args:
        user_id: The identifier of the caller.
        group_id: The identifier of the study group.
        member_user_id: The identifier of the member that is removed.

    Returns:
        The state of the removal.
    """
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    if not member_user_id or not str(member_user_id).strip():
        return {"success": False, "error": "member_user_id is required"}

    group_id = str(group_id).strip()

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": f"User '{user_id}' not found"}

        member_id = _resolve_user_id(cursor, member_user_id)
        if member_id is None:
            return {"success": False, "error": f"User '{member_user_id}' not found"}

        if _get_active_group(cursor, group_id) is None:
            return {"success": False, "error": "Study group not found"}

        if not _is_group_admin(_get_membership(cursor, group_id, caller_id)):
            return {
                "success": False,
                "error": "Only the group owner or an admin can remove a member",
            }

        if member_id == caller_id:
            return {
                "success": False,
                "error": "A user cannot remove itself from a study group",
            }

        target = _get_membership(cursor, group_id, member_id)
        if target is None:
            return {
                "success": False,
                "error": "Member not found in this study group",
            }

        if target["role"] == "owner":
            return {
                "success": False,
                "error": "The owner of the study group cannot be removed",
            }

        cursor.execute(f"""
            DELETE FROM {DB_SCHEMA}.study_group_members
            WHERE group_id = %s AND user_id = %s
        """, (group_id, member_id))

        conn.commit()

        return {
            "success": True,
            "group_id": group_id,
            "user_id": member_id,
            "removed": True,
            "message": "Member removed from the study group successfully",
        }
    except Exception as error:
        if conn is not None:
            conn.rollback()
        logger.error(f"Error removing study group member: {error}")
        return {"success": False, "error": str(error)}
    finally:
        if conn is not None:
            conn.close()


def update_study_group_member_role(user_id: str, group_id: str,
                                   member_user_id: str,
                                   role: str) -> Dict[str, Any]:
    """
    Change the role of a study group member.

    Only the owner or an admin of the group may change a role. The role is
    either "admin" or "member", the owner role is managed by the group
    creation and cannot be set here.

    Args:
        user_id: The identifier of the caller.
        group_id: The identifier of the study group.
        member_user_id: The identifier of the member whose role changes.
        role: The new role of the member.

    Returns:
        The new role of the member.
    """
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    if not member_user_id or not str(member_user_id).strip():
        return {"success": False, "error": "member_user_id is required"}

    if not role or not str(role).strip():
        return {"success": False, "error": "role is required"}

    group_id = str(group_id).strip()
    role = str(role).strip().lower()

    if role not in ASSIGNABLE_ROLES:
        return {
            "success": False,
            "error": "role must be either 'admin' or 'member'",
        }

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        caller_id = _resolve_user_id(cursor, user_id)
        if caller_id is None:
            return {"success": False, "error": f"User '{user_id}' not found"}

        member_id = _resolve_user_id(cursor, member_user_id)
        if member_id is None:
            return {"success": False, "error": f"User '{member_user_id}' not found"}

        if _get_active_group(cursor, group_id) is None:
            return {"success": False, "error": "Study group not found"}

        if not _is_group_admin(_get_membership(cursor, group_id, caller_id)):
            return {
                "success": False,
                "error": "Only the group owner or an admin can change a member role",
            }

        target = _get_membership(cursor, group_id, member_id)
        if target is None:
            return {
                "success": False,
                "error": "Member not found in this study group",
            }

        if target["role"] == "owner":
            return {
                "success": False,
                "error": "The role of the study group owner cannot be changed",
            }

        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.study_group_members
            SET role = %s
            WHERE group_id = %s AND user_id = %s
            RETURNING role
        """, (role, group_id, member_id))
        updated = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "group_id": group_id,
            "user_id": member_id,
            "role": updated["role"],
            "message": "Member role updated successfully",
        }
    except Exception as error:
        if conn is not None:
            conn.rollback()
        logger.error(f"Error updating study group member role: {error}")
        return {"success": False, "error": str(error)}
    finally:
        if conn is not None:
            conn.close()
