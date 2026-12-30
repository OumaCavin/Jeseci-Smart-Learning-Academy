#!/usr/bin/env python3
"""
Advanced Collaboration Store Module

This module handles all business logic for advanced collaboration features including:
- Reputation and upvoting system
- Study groups with shared workspaces
- Mentorship connections
- Content moderation
- Peer review system
"""

import os
import sys
import uuid
import json
from datetime import datetime, date
from typing import Optional, Dict, Any, List
from decimal import Decimal

# Ensure proper path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from logger_config import logger
import psycopg2
from psycopg2 import extras

# Database configuration
DB_SCHEMA = os.getenv("DB_SCHEMA", "jeseci_academy")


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
# REPUTATION SYSTEM FUNCTIONS
# ==============================================================================

def get_user_reputation(user_id: int) -> Optional[Dict[str, Any]]:
    """Get reputation profile for a user"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.user_reputation WHERE user_id = %s
        """, (user_id,))
        result = cursor.fetchone()
        return dict(result) if result else None
    finally:
        conn.close()


def create_or_update_reputation(user_id: int, event_type: str, points_change: int, 
                                 target_user_id: Optional[int] = None,
                                 content_id: Optional[str] = None,
                                 content_type: Optional[str] = None,
                                 reason: Optional[str] = None) -> Dict[str, Any]:
    """Create a reputation event and update user reputation"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Create the reputation event
        event_id = generate_id("rep_evt")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.reputation_events 
            (event_id, user_id, event_type, points_change, target_user_id, content_id, content_type, reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (event_id, user_id, event_type, points_change, target_user_id, content_id, content_type, reason))
        
        # Update or create user reputation
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.user_reputation (user_id, reputation_points, level)
            VALUES (%s, %s, 1)
            ON CONFLICT (user_id) DO UPDATE SET
                reputation_points = {DB_SCHEMA}.user_reputation.reputation_points + EXCLUDED.reputation_points,
                updated_at = CURRENT_TIMESTAMP
            RETURNING *
        """, (user_id, points_change))
        
        reputation = cursor.fetchone()
        
        # Update counters based on event type
        if event_type == 'upvote_received':
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.user_reputation SET total_upvotes_received = total_upvotes_received + 1
                WHERE user_id = %s
            """, (target_user_id,))
        elif event_type == 'downvote_received':
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.user_reputation SET total_downvotes_received = total_downvotes_received + 1
                WHERE user_id = %s
            """, (target_user_id,))
        elif event_type == 'answer_accepted':
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.user_reputation SET total_accepted_answers = total_accepted_answers + 1
                WHERE user_id = %s
            """, (target_user_id,))
        
        # Update level based on points
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.user_reputation SET
                level = CASE
                    WHEN reputation_points >= 10000 THEN 10
                    WHEN reputation_points >= 5000 THEN 9
                    WHEN reputation_points >= 2500 THEN 8
                    WHEN reputation_points >= 1000 THEN 7
                    WHEN reputation_points >= 500 THEN 6
                    WHEN reputation_points >= 250 THEN 5
                    WHEN reputation_points >= 100 THEN 4
                    WHEN reputation_points >= 50 THEN 3
                    WHEN reputation_points >= 25 THEN 2
                    ELSE 1
                END
            WHERE user_id = %s
        """, (user_id,))
        
        conn.commit()
        
        return {
            "success": True,
            "event_id": event_id,
            "points_change": points_change,
            "message": f"Reputation event recorded: {event_type}"
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error creating reputation event: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def upvote_content(user_id: int, content_id: str, content_type: str, vote_type: int = 1) -> Dict[str, Any]:
    """Upvote or downvote content"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Check if already voted
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.content_upvotes 
            WHERE user_id = %s AND content_id = %s AND content_type = %s
        """, (user_id, content_id, content_type))
        existing_vote = cursor.fetchone()
        
        if existing_vote:
            if existing_vote['vote_type'] == vote_type:
                # Remove vote if clicking same button
                cursor.execute(f"""
                    DELETE FROM {DB_SCHEMA}.content_upvotes 
                    WHERE user_id = %s AND content_id = %s AND content_type = %s
                """, (user_id, content_id, content_type))
                vote_change = -vote_type
                action = "removed"
            else:
                # Change vote
                cursor.execute(f"""
                    UPDATE {DB_SCHEMA}.content_upvotes SET vote_type = %s
                    WHERE user_id = %s AND content_id = %s AND content_type = %s
                """, (vote_type, user_id, content_id, content_type))
                vote_change = 2 * vote_type
                action = "changed"
        else:
            # Create new vote
            upvote_id = generate_id("up")
            cursor.execute(f"""
                INSERT INTO {DB_SCHEMA}.content_upvotes (upvote_id, user_id, content_id, content_type, vote_type)
                VALUES (%s, %s, %s, %s, %s)
            """, (upvote_id, user_id, content_id, content_type, vote_type))
            vote_change = vote_type
            action = "added"
        
        # Update like count on content
        if content_type == 'forum_post':
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.forum_posts SET like_count = like_count + %s
                WHERE post_id = %s
            """, (vote_change, content_id))
            # Get author
            cursor.execute(f"SELECT user_id FROM {DB_SCHEMA}.forum_posts WHERE post_id = %s", (content_id,))
            post = cursor.fetchone()
        elif content_type == 'forum_thread':
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.forum_threads SET like_count = like_count + %s
                WHERE thread_id = %s
            """, (vote_change, content_id))
            cursor.execute(f"SELECT user_id FROM {DB_SCHEMA}.forum_threads WHERE thread_id = %s", (content_id,))
            post = cursor.fetchone()
        elif content_type == 'content_comment':
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.content_comments SET like_count = like_count + %s
                WHERE comment_id = %s
            """, (vote_change, content_id))
            cursor.execute(f"SELECT user_id FROM {DB_SCHEMA}.content_comments WHERE comment_id = %s", (content_id,))
            post = cursor.fetchone()
        else:
            post = None
        
        # Award reputation points to content author
        if post and post['user_id'] != user_id:
            points = vote_type * 10  # 10 points per upvote
            create_or_update_reputation(
                user_id=post['user_id'],
                event_type='upvote_received' if vote_type > 0 else 'downvote_received',
                points_change=points,
                content_id=content_id,
                content_type=content_type
            )
        
        conn.commit()
        
        return {
            "success": True,
            "action": action,
            "vote_change": vote_change,
            "message": f"Vote {action} successfully"
        }
    except Exception as e:
        conn.rollback()
        logger.error(f"Error upvoting content: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_leaderboard(limit: int = 10) -> List[Dict[str, Any]]:
    """Get reputation leaderboard"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        cursor.execute(f"""
            SELECT r.*, u.username, up.avatar_url
            FROM {DB_SCHEMA}.user_reputation r
            JOIN {DB_SCHEMA}.users u ON r.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON r.user_id = u.id
            ORDER BY r.reputation_points DESC
            LIMIT %s
        """, (limit,))
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


# ==============================================================================
# STUDY GROUPS FUNCTIONS
# ==============================================================================

def create_study_group(name: str, description: str, created_by: int, 
                       learning_goal: Optional[str] = None,
                       target_topic: Optional[str] = None,
                       is_public: bool = True) -> Dict[str, Any]:
    """Create a new study group"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        group_id = generate_id("sg")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_groups 
            (group_id, name, description, learning_goal, target_topic, is_public, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (group_id, name, description, learning_goal, target_topic, is_public, created_by))
        
        group = cursor.fetchone()
        
        # Add creator as owner
        membership_id = generate_id("sgm")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_members 
            (membership_id, group_id, user_id, role)
            VALUES (%s, %s, %s, 'owner')
        """, (membership_id, group_id, created_by))
        
        conn.commit()
        
        return {"success": True, "group": dict(group)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error creating study group: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_study_groups(is_public: bool = True, topic: Optional[str] = None, 
                     limit: int = 20, offset: int = 0) -> List[Dict[str, Any]]:
    """Get list of study groups"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        query = f"""
            SELECT g.*, u.username as creator_name,
                   (SELECT COUNT(*) FROM {DB_SCHEMA}.study_group_members WHERE group_id = g.group_id) as member_count
            FROM {DB_SCHEMA}.study_groups g
            JOIN {DB_SCHEMA}.users u ON g.created_by = u.id
            WHERE g.is_active = TRUE AND g.is_public = %s
        """
        params = [is_public]
        
        if topic:
            query += " AND g.target_topic = %s"
            params.append(topic)
        
        query += f" ORDER BY g.created_at DESC LIMIT %s OFFSET %s"
        params.extend([limit, offset])
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def join_study_group(group_id: str, user_id: int) -> Dict[str, Any]:
    """Join a study group"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Check if group exists and has space
        cursor.execute(f"SELECT * FROM {DB_SCHEMA}.study_groups WHERE group_id = %s AND is_active = TRUE", (group_id,))
        group = cursor.fetchone()
        
        if not group:
            return {"success": False, "error": "Study group not found"}
        
        if group['max_members'] <= 0:
            return {"success": False, "error": "Study group is full"}
        
        # Check if already a member
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.study_group_members WHERE group_id = %s AND user_id = %s
        """, (group_id, user_id))
        if cursor.fetchone():
            return {"success": False, "error": "Already a member of this group"}
        
        # Add member
        membership_id = generate_id("sgm")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_members (membership_id, group_id, user_id, role)
            VALUES (%s, %s, %s, 'member')
        """, (membership_id, group_id, user_id))
        
        conn.commit()
        
        return {"success": True, "message": "Successfully joined study group"}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error joining study group: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def create_group_note(group_id: str, author_id: int, title: str, content: str, 
                      tags: Optional[List[str]] = None) -> Dict[str, Any]:
    """Create a shared note in a study group"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Verify membership
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.study_group_members WHERE group_id = %s AND user_id = %s
        """, (group_id, author_id))
        if not cursor.fetchone():
            return {"success": False, "error": "You must be a member to add notes"}
        
        note_id = generate_id("sgn")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_notes 
            (note_id, group_id, author_id, title, content, tags)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (note_id, group_id, author_id, title, content, tags or []))
        
        note = cursor.fetchone()
        conn.commit()
        
        return {"success": True, "note": dict(note)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error creating group note: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_group_notes(group_id: str, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    """Get notes from a study group"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        cursor.execute(f"""
            SELECT n.*, u.username as author_name
            FROM {DB_SCHEMA}.study_group_notes n
            JOIN {DB_SCHEMA}.users u ON n.author_id = u.id
            WHERE n.group_id = %s
            ORDER BY n.is_pinned DESC, n.created_at DESC
            LIMIT %s OFFSET %s
        """, (group_id, limit, offset))
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def create_group_goal(group_id: str, title: str, description: Optional[str] = None,
                      target_completion_date: Optional[date] = None) -> Dict[str, Any]:
    """Create a group learning goal"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        goal_id = generate_id("sgg")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_goals 
            (goal_id, group_id, title, description, target_completion_date)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
        """, (goal_id, group_id, title, description, target_completion_date))
        
        goal = cursor.fetchone()
        conn.commit()
        
        return {"success": True, "goal": dict(goal)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error creating group goal: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_group_goals(group_id: str) -> List[Dict[str, Any]]:
    """Get all goals for a study group"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.study_group_goals 
            WHERE group_id = %s
            ORDER BY is_completed ASC, target_completion_date ASC
        """, (group_id,))
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def send_group_message(group_id: str, user_id: int, content: str, 
                       message_type: str = 'text', file_url: Optional[str] = None) -> Dict[str, Any]:
    """Send a message to group chat"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Verify membership
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.study_group_members WHERE group_id = %s AND user_id = %s
        """, (group_id, user_id))
        if not cursor.fetchone():
            return {"success": False, "error": "You must be a member to send messages"}
        
        message_id = generate_id("sgmsg")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_messages 
            (message_id, group_id, user_id, content, message_type, file_url)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (message_id, group_id, user_id, content, message_type, file_url))
        
        message = cursor.fetchone()
        
        # Update last active time for member
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.study_group_members SET last_active_at = CURRENT_TIMESTAMP
            WHERE group_id = %s AND user_id = %s
        """, (group_id, user_id))
        
        conn.commit()
        
        return {"success": True, "message": dict(message)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error sending group message: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_group_messages(group_id: str, limit: int = 50, before_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Get messages from group chat"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        query = f"""
            SELECT m.*, u.username, up.avatar_url
            FROM {DB_SCHEMA}.study_group_messages m
            JOIN {DB_SCHEMA}.users u ON m.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON m.user_id = u.id
            WHERE m.group_id = %s
        """
        params = [group_id]
        
        if before_id:
            query += " AND m.message_id < %s"
            params.append(before_id)
        
        query += f" ORDER BY m.created_at DESC LIMIT %s"
        params.append(limit)
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


# ==============================================================================
# MENTORSHIP SYSTEM FUNCTIONS
# ==============================================================================

def create_mentor_profile(user_id: int, expertise_areas: List[str], 
                          bio: Optional[str] = None,
                          years_experience: int = 0,
                          teaching_style: Optional[str] = None,
                          availability_hours: Optional[str] = None,
                          max_mentees: int = 3) -> Dict[str, Any]:
    """Create or update mentor profile"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.mentorship_profiles 
            (user_id, expertise_areas, bio, years_experience, teaching_style, availability_hours, max_mentees)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                expertise_areas = EXCLUDED.expertise_areas,
                bio = EXCLUDED.bio,
                years_experience = EXCLUDED.years_experience,
                teaching_style = EXCLUDED.teaching_style,
                availability_hours = EXCLUDED.availability_hours,
                max_mentees = EXCLUDED.max_mentees,
                updated_at = CURRENT_TIMESTAMP
            RETURNING *
        """, (user_id, expertise_areas, bio, years_experience, teaching_style, availability_hours, max_mentees))
        
        profile = cursor.fetchone()
        conn.commit()
        
        return {"success": True, "profile": dict(profile)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error creating mentor profile: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def search_mentors(expertise_areas: Optional[List[str]] = None,
                   is_available: bool = True,
                   limit: int = 20) -> List[Dict[str, Any]]:
    """Search for available mentors"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        query = f"""
            SELECT mp.*, u.username, up.first_name, up.last_name, up.avatar_url, up.bio as user_bio
            FROM {DB_SCHEMA}.mentorship_profiles mp
            JOIN {DB_SCHEMA}.users u ON mp.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON mp.user_id = u.id
            WHERE mp.is_available = %s AND u.is_active = TRUE
        """
        params = [is_available]
        
        if expertise_areas:
            query += " AND mp.expertise_areas && %s"
            params.append(expertise_areas)
        
        query += f" ORDER BY mp.average_rating DESC, mp.total_sessions_completed DESC LIMIT %s"
        params.append(limit)
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def request_mentorship(mentor_id: int, mentee_id: int, topic: str,
                       goals: Optional[str] = None,
                       preferred_schedule: Optional[str] = None,
                       message: Optional[str] = None) -> Dict[str, Any]:
    """Request mentorship from a mentor"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Check if mentor exists and is available
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.mentorship_profiles 
            WHERE user_id = %s AND is_available = TRUE
        """, (mentor_id,))
        mentor = cursor.fetchone()
        
        if not mentor:
            return {"success": False, "error": "Mentor not available"}
        
        if mentor['current_mentees_count'] >= mentor['max_mentees']:
            return {"success": False, "error": "Mentor has reached maximum mentees"}
        
        # Check for existing request
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.mentorship_requests 
            WHERE mentor_id = %s AND mentee_id = %s AND status IN ('pending', 'accepted')
        """, (mentor_id, mentee_id))
        if cursor.fetchone():
            return {"success": False, "error": "Active mentorship request already exists"}
        
        request_id = generate_id("msr")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.mentorship_requests 
            (request_id, mentor_id, mentee_id, topic, goals, preferred_schedule, message)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (request_id, mentor_id, mentee_id, topic, goals, preferred_schedule, message))
        
        request = cursor.fetchone()
        conn.commit()
        
        return {"success": True, "request": dict(request)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error requesting mentorship: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def respond_to_mentorship_request(request_id: str, status: str, 
                                  response_message: Optional[str] = None) -> Dict[str, Any]:
    """Respond to a mentorship request"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.mentorship_requests WHERE request_id = %s
        """, (request_id,))
        request = cursor.fetchone()
        
        if not request:
            return {"success": False, "error": "Request not found"}
        
        if request['status'] != 'pending':
            return {"success": False, "error": "Request already processed"}
        
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.mentorship_requests 
            SET status = %s, response_message = %s, responded_at = CURRENT_TIMESTAMP
            WHERE request_id = %s
            RETURNING *
        """, (status, response_message, request_id))
        
        # If accepted, update mentor's mentee count
        if status == 'accepted':
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.mentorship_profiles 
                SET current_mentees_count = current_mentees_count + 1
                WHERE user_id = %s
            """, (request['mentor_id'],))
        
        conn.commit()
        
        return {"success": True, "message": f"Request {status}"}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error responding to mentorship request: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def schedule_mentorship_session(mentorship_id: int, scheduled_at: datetime,
                                duration_minutes: int = 60,
                                topic: Optional[str] = None) -> Dict[str, Any]:
    """Schedule a mentorship session"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Verify mentorship exists
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.mentorship_requests WHERE id = %s AND status = 'accepted'
        """, (mentorship_id,))
        mentorship = cursor.fetchone()
        
        if not mentorship:
            return {"success": False, "error": "Active mentorship not found"}
        
        session_id = generate_id("mss")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.mentorship_sessions 
            (session_id, mentorship_id, mentor_id, mentee_id, scheduled_at, duration_minutes, topic)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (session_id, mentorship_id, mentorship['mentor_id'], mentorship['mentee_id'], 
              scheduled_at, duration_minutes, topic))
        
        session = cursor.fetchone()
        conn.commit()
        
        return {"success": True, "session": dict(session)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error scheduling mentorship session: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def complete_mentorship_session(session_id: str, mentor_feedback: Optional[str] = None,
                                mentee_feedback: Optional[str] = None,
                                mentor_rating: Optional[int] = None,
                                mentee_rating: Optional[int] = None,
                                outcome: Optional[str] = None) -> Dict[str, Any]:
    """Complete a mentorship session with feedback"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.mentorship_sessions WHERE session_id = %s
        """, (session_id,))
        session = cursor.fetchone()
        
        if not session:
            return {"success": False, "error": "Session not found"}
        
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.mentorship_sessions 
            SET status = 'completed', ended_at = CURRENT_TIMESTAMP,
                mentor_feedback = %s, mentee_feedback = %s,
                mentor_rating = %s, mentee_rating = %s, outcome = %s
            WHERE session_id = %s
            RETURNING *
        """, (mentor_feedback, mentee_feedback, mentor_rating, mentee_rating, outcome, session_id))
        
        # Update mentor stats
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.mentorship_profiles 
            SET total_sessions_completed = total_sessions_completed + 1
            WHERE user_id = %s
        """, (session['mentor_id'],))
        
        # Update mentor rating
        if mentee_rating:
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.mentorship_profiles 
                SET average_rating = (
                    SELECT COALESCE(AVG(mentee_rating), 0)
                    FROM {DB_SCHEMA}.mentorship_sessions
                    WHERE mentor_id = %s AND mentee_rating IS NOT NULL
                )
                WHERE user_id = %s
            """, (session['mentor_id'], session['mentor_id']))
        
        # Award reputation points
        if session['mentor_id']:
            create_or_update_reputation(
                user_id=session['mentor_id'],
                event_type='mentorship_completed',
                points_change=50,
                reason="Completed mentorship session"
            )
        
        conn.commit()
        
        return {"success": True, "message": "Session completed successfully"}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error completing mentorship session: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


# ==============================================================================
# MODERATION FUNCTIONS
# ==============================================================================

def report_content(reporter_id: int, content_id: str, content_type: str,
                   report_reason: str, additional_info: Optional[str] = None,
                   priority: str = 'normal') -> Dict[str, Any]:
    """Report content for moderation"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        report_id = generate_id("rep")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.content_reports 
            (report_id, reporter_id, content_id, content_type, report_reason, additional_info, priority)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (report_id, reporter_id, content_id, content_type, report_reason, additional_info, priority))
        
        report = cursor.fetchone()
        
        # Add to moderation queue
        queue_id = generate_id("mq")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.moderation_queue (queue_id, content_id, content_type, report_id, priority)
            VALUES (%s, %s, %s, %s, %s)
        """, (queue_id, content_id, content_type, report['id'], priority))
        
        conn.commit()
        
        return {"success": True, "report": dict(report)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error reporting content: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_moderation_queue(status: str = 'pending', priority: Optional[str] = None,
                         limit: int = 20, offset: int = 0) -> List[Dict[str, Any]]:
    """Get items from moderation queue"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        query = f"""
            SELECT q.*, r.report_reason, r.additional_info, r.reporter_id,
                   u.username as reporter_username
            FROM {DB_SCHEMA}.moderation_queue q
            LEFT JOIN {DB_SCHEMA}.content_reports r ON q.report_id = r.id
            LEFT JOIN {DB_SCHEMA}.users u ON r.reporter_id = u.id
            WHERE q.status = %s
        """
        params = [status]
        
        if priority:
            query += " AND q.priority = %s"
            params.append(priority)
        
        query += f" ORDER BY q.priority DESC, q.submitted_at ASC LIMIT %s OFFSET %s"
        params.extend([limit, offset])
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def take_moderation_action(moderator_id: int, content_id: str, content_type: str,
                           action_type: str, reason: Optional[str] = None,
                           notes: Optional[str] = None) -> Dict[str, Any]:
    """Take moderation action on content"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        action_id = generate_id("ma")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.moderation_actions 
            (action_id, moderator_id, content_id, content_type, action_type, reason, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (action_id, moderator_id, content_id, content_type, action_type, reason, notes))
        
        # Update related queue item
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.moderation_queue 
            SET status = 'resolved', resolved_at = CURRENT_TIMESTAMP,
                resolution_summary = %s
            WHERE content_id = %s AND status != 'resolved'
        """, (f"Action taken: {action_type}", content_id))
        
        # Update related reports
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.content_reports 
            SET status = 'resolved', reviewed_by = %s, reviewed_at = CURRENT_TIMESTAMP,
                resolution_notes = %s
            WHERE content_id = %s AND status = 'pending'
        """, (moderator_id, f"Action taken: {action_type}", content_id))
        
        # Perform the actual action on content (soft delete)
        if action_type == 'content_removed':
            if content_type == 'forum_post':
                cursor.execute(f"UPDATE {DB_SCHEMA}.forum_posts SET is_deleted = TRUE WHERE post_id = %s", (content_id,))
            elif content_type == 'forum_thread':
                cursor.execute(f"UPDATE {DB_SCHEMA}.forum_threads SET is_deleted = TRUE WHERE thread_id = %s", (content_id,))
            elif content_type == 'content_comment':
                cursor.execute(f"UPDATE {DB_SCHEMA}.content_comments SET is_deleted = TRUE WHERE comment_id = %s", (content_id,))
        
        conn.commit()
        
        return {"success": True, "action_id": action_id}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error taking moderation action: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_moderation_stats() -> Dict[str, Any]:
    """Get moderation statistics"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Pending reports
        cursor.execute(f"""
            SELECT COUNT(*) as count FROM {DB_SCHEMA}.content_reports WHERE status = 'pending'
        """)
        pending = cursor.fetchone()['count']
        
        # Reports by reason
        cursor.execute(f"""
            SELECT report_reason, COUNT(*) as count
            FROM {DB_SCHEMA}.content_reports
            GROUP BY report_reason
        """)
        by_reason = {row['report_reason']: row['count'] for row in cursor.fetchall()}
        
        # Recent actions
        cursor.execute(f"""
            SELECT COUNT(*) as count FROM {DB_SCHEMA}.moderation_actions 
            WHERE created_at > CURRENT_TIMESTAMP - INTERVAL '24 hours'
        """)
        recent_actions = cursor.fetchone()['count']
        
        return {
            "pending_reports": pending,
            "reports_by_reason": by_reason,
            "recent_actions": recent_actions
        }
    finally:
        conn.close()


# ==============================================================================
# PEER REVIEW SYSTEM FUNCTIONS
# ==============================================================================

def create_peer_review_submission(user_id: int, title: str, description: str,
                                  content_type: str,
                                  related_content_id: Optional[str] = None,
                                  related_content_type: Optional[str] = None,
                                  max_reviewers: int = 2) -> Dict[str, Any]:
    """Create a submission for peer review"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        submission_id = generate_id("prs")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.peer_review_submissions 
            (submission_id, user_id, title, description, content_type, 
             related_content_id, related_content_type, max_reviewers)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (submission_id, user_id, title, description, content_type,
              related_content_id, related_content_type, max_reviewers))
        
        submission = cursor.fetchone()
        conn.commit()
        
        return {"success": True, "submission": dict(submission)}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error creating peer review submission: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def assign_peer_reviewer(submission_id: str, reviewer_id: int,
                         deadline: Optional[date] = None) -> Dict[str, Any]:
    """Assign a reviewer to a submission"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Check submission exists and needs reviewers
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.peer_review_submissions 
            WHERE submission_id = %s AND status = 'open'
        """, (submission_id,))
        submission = cursor.fetchone()
        
        if not submission:
            return {"success": False, "error": "Submission not found or not open for review"}
        
        if submission['current_reviewers'] >= submission['max_reviewers']:
            return {"success": False, "error": "Maximum reviewers reached"}
        
        # Check if already assigned
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.peer_review_assignments 
            WHERE submission_id = %s AND reviewer_id = %s
        """, (submission_id, reviewer_id))
        if cursor.fetchone():
            return {"success": False, "error": "Already assigned as reviewer"}
        
        assignment_id = generate_id("pra")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.peer_review_assignments 
            (assignment_id, submission_id, reviewer_id, deadline)
            VALUES (%s, %s, %s, %s)
            RETURNING *
        """, (assignment_id, submission_id, reviewer_id, deadline))
        
        # Update submission reviewer count
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.peer_review_submissions 
            SET current_reviewers = current_reviewers + 1
            WHERE submission_id = %s
        """, (submission_id,))
        
        conn.commit()
        
        return {"success": True, "assignment_id": assignment_id}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error assigning peer reviewer: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def submit_peer_review(assignment_id: str, reviewer_id: int,
                       overall_rating: int, strengths: str,
                       improvements: str, comments: str) -> Dict[str, Any]:
    """Submit peer review feedback"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Get assignment
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.peer_review_assignments 
            WHERE assignment_id = %s AND reviewer_id = %s
        """, (assignment_id, reviewer_id))
        assignment = cursor.fetchone()
        
        if not assignment:
            return {"success": False, "error": "Assignment not found"}
        
        if assignment['status'] == 'completed':
            return {"success": False, "error": "Review already submitted"}
        
        feedback_id = generate_id("prf")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.peer_review_feedback 
            (feedback_id, assignment_id, submission_id, reviewer_id, 
             overall_rating, strengths, improvements, comments)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (feedback_id, assignment_id, assignment['submission_id'], reviewer_id,
              overall_rating, strengths, improvements, comments))
        
        # Update assignment status
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.peer_review_assignments 
            SET status = 'completed', completed_at = CURRENT_TIMESTAMP
            WHERE assignment_id = %s
        """, (assignment_id,))
        
        # Check if all reviews are complete
        cursor.execute(f"""
            SELECT COUNT(*) as completed
            FROM {DB_SCHEMA}.peer_review_assignments
            WHERE submission_id = %s AND status = 'completed'
        """, (assignment['submission_id'],))
        completed_count = cursor.fetchone()['completed']
        
        cursor.execute(f"""
            SELECT * FROM {DB_SCHEMA}.peer_review_submissions WHERE submission_id = %s
        """, (assignment['submission_id'],))
        submission = cursor.fetchone()
        
        if completed_count >= submission['max_reviewers']:
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.peer_review_submissions 
                SET status = 'completed'
                WHERE submission_id = %s
            """, (assignment['submission_id'],))
        
        # Award reputation points to reviewer
        create_or_update_reputation(
            user_id=reviewer_id,
            event_type='peer_review_completed',
            points_change=25,
            reason="Completed peer review"
        )
        
        conn.commit()
        
        return {"success": True, "feedback_id": feedback_id}
    except Exception as e:
        conn.rollback()
        logger.error(f"Error submitting peer review: {e}")
        return {"success": False, "error": str(e)}
    finally:
        conn.close()


def get_submission_reviews(submission_id: str) -> List[Dict[str, Any]]:
    """Get all reviews for a submission"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        cursor.execute(f"""
            SELECT f.*, u.username, up.avatar_url
            FROM {DB_SCHEMA}.peer_review_feedback f
            JOIN {DB_SCHEMA}.users u ON f.reviewer_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON f.reviewer_id = u.id
            WHERE f.submission_id = %s
            ORDER BY f.created_at ASC
        """, (submission_id,))
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_my_submissions(user_id: int, status: Optional[str] = None) -> List[Dict[str, Any]]:
    """Get peer review submissions for user"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        query = f"""
            SELECT s.*, 
                   (SELECT COUNT(*) FROM {DB_SCHEMA}.peer_review_feedback WHERE submission_id = s.submission_id) as feedback_count
            FROM {DB_SCHEMA}.peer_review_submissions s
            WHERE s.user_id = %s
        """
        params = [user_id]
        
        if status:
            query += " AND s.status = %s"
            params.append(status)
        
        query += " ORDER BY s.created_at DESC"
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_my_review_assignments(user_id: int, status: Optional[str] = None) -> List[Dict[str, Any]]:
    """Get review assignments for user"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        query = f"""
            SELECT a.*, s.title as submission_title, s.description as submission_description,
                   u.username as author_username
            FROM {DB_SCHEMA}.peer_review_assignments a
            JOIN {DB_SCHEMA}.peer_review_submissions s ON a.submission_id = s.submission_id
            JOIN {DB_SCHEMA}.users u ON s.user_id = u.id
            WHERE a.reviewer_id = %s
        """
        params = [user_id]
        
        if status:
            query += " AND a.status = %s"
            params.append(status)
        
        query += " ORDER BY a.assigned_at DESC"
        
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_all_reviewers_for_submission(submission_id: str) -> List[Dict[str, Any]]:
    """Get all reviewers assigned to a submission"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        cursor.execute(f"""
            SELECT a.*, u.username, u.email, up.avatar_url
            FROM {DB_SCHEMA}.peer_review_assignments a
            JOIN {DB_SCHEMA}.users u ON a.reviewer_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE a.submission_id = %s
            ORDER BY a.assigned_at ASC
        """, (submission_id,))
        return [dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def check_user_has_submission(user_id: int, submission_id: str) -> bool:
    """Check if a user owns a submission"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT 1 FROM {DB_SCHEMA}.peer_review_submissions
            WHERE user_id = %s AND submission_id = %s
        """, (user_id, submission_id))
        return cursor.fetchone() is not None
    finally:
        conn.close()


def check_user_is_reviewer(user_id: int, submission_id: str) -> bool:
    """Check if a user is assigned as reviewer for a submission"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        sql = "SELECT 1 FROM {}_peer_review_assignments WHERE reviewer_id = %s AND submission_id = %s".format(DB_SCHEMA)
        cursor.execute(sql, (user_id, submission_id))
        return cursor.fetchone() is not None
    finally:
        conn.close()


# ==============================================================================
# COMMUNITY FEATURES
# ==============================================================================


def _default_forum_id(cursor) -> str:
    """
    Get the forum that community posts are attached to.

    A thread has to belong to a forum, so the general discussion forum is used
    when it exists.
    """
    cursor.execute(f"""
        SELECT forum_id FROM {DB_SCHEMA}.forums
        WHERE is_active = TRUE
        ORDER BY sort_order ASC, forum_id ASC
        LIMIT 1
    """)
    row = cursor.fetchone()
    return row["forum_id"] if row else "forum_general"


def create_community_post(user_id: int, content: str,
                          media_urls: Optional[List[str]] = None,
                          tags: Optional[List[str]] = None,
                          is_public: bool = True) -> Dict[str, Any]:
    """
    Create a community post.

    A post belongs to a thread, so a thread is created for it as well. The
    thread takes the opening words of the post as its title.
    """
    if not content or not content.strip():
        return {"success": False, "error": "Post content is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        thread_id = generate_id("thread")
        title = content.strip()[:100]
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.forum_threads
            (thread_id, forum_id, user_id, title, content, is_active, view_count, reply_count)
            VALUES (%s, %s, %s, %s, %s, TRUE, 0, 0)
            RETURNING thread_id
        """, (thread_id, _default_forum_id(cursor), user_id, title, content.strip()))
        created_thread = cursor.fetchone()

        post_id = generate_id("post")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.forum_posts
            (post_id, thread_id, user_id, content, like_count, is_accepted_answer, is_active)
            VALUES (%s, %s, %s, %s, 0, FALSE, TRUE)
            RETURNING post_id, created_at
        """, (post_id, created_thread["thread_id"], user_id, content.strip()))
        created_post = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "post_id": created_post["post_id"],
            "thread_id": created_thread["thread_id"],
            "media_urls": media_urls or [],
            "tags": tags or [],
            "is_public": is_public,
            "created_at": created_post["created_at"],
            "message": "Post created successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error creating community post: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def _content_type_for_comment(target_id: str) -> str:
    """
    Get the content type of a comment target.

    The database only accepts a fixed set of content types, so a forum post is
    recorded as a forum post comment.
    """
    if str(target_id).startswith("post_"):
        return "forum_post"
    if str(target_id).startswith("thread_"):
        return "forum_thread"
    if str(target_id).startswith("concept_"):
        return "concept"
    if str(target_id).startswith("course_"):
        return "course"
    if str(target_id).startswith("path_"):
        return "learning_path"
    return "course"


def add_community_comment(user_id: int, post_id: str, text: str,
                           parent_id: Optional[str] = None) -> Dict[str, Any]:
    """Add a comment to a community post."""
    if not post_id or not str(post_id).strip():
        return {"success": False, "error": "post_id is required"}

    if not text or not text.strip():
        return {"success": False, "error": "Comment text is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT post_id FROM {DB_SCHEMA}.forum_posts
            WHERE post_id = %s AND is_active = TRUE AND is_deleted = FALSE
        """, (post_id,))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Post not found"}

        comment_id = generate_id("comment")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.content_comments
            (comment_id, user_id, content_id, content_type, parent_comment_id, content, like_count, is_active)
            VALUES (%s, %s, %s, %s, %s, %s, 0, TRUE)
            RETURNING comment_id, created_at
        """, (comment_id, user_id, post_id, _content_type_for_comment(post_id),
               parent_id or None, text.strip()))
        created = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "comment_id": created["comment_id"],
            "post_id": post_id,
            "parent_id": parent_id,
            "created_at": created["created_at"],
            "message": "Comment added successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error adding community comment: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_community_comments(post_id: str, limit: int = 20,
                            offset: int = 0) -> Dict[str, Any]:
    """Get the comments of a community post."""
    if not post_id or not str(post_id).strip():
        return {"success": False, "error": "post_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT c.comment_id, c.content, c.parent_comment_id, c.like_count, c.created_at,
                   u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.content_comments c
            JOIN {DB_SCHEMA}.users u ON c.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE c.content_id = %s AND c.content_type = 'post'
              AND c.is_active = TRUE AND c.is_deleted = FALSE
            ORDER BY c.created_at ASC
            LIMIT %s OFFSET %s
        """, (post_id, limit, offset))
        comments = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.content_comments
            WHERE content_id = %s AND content_type = 'post'
              AND is_active = TRUE AND is_deleted = FALSE
        """, (post_id,))
        total = cursor.fetchone()["total"]

        return {
            "success": True,
            "comments": comments,
            "total": total,
            "post_id": post_id,
        }
    except Exception as error:
        logger.error(f"Error getting community comments: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_community_posts(user_id: Optional[int] = None, limit: int = 20,
                        offset: int = 0,
                        filter_type: str = "all") -> Dict[str, Any]:
    """
    Get the community posts.

    The filter selects between every post, the posts of the connections and
    the posts of the user themselves.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        where = "p.is_active = TRUE AND p.is_deleted = FALSE"
        params = []

        if filter_type == "mine" and user_id:
            where += " AND p.user_id = %s"
            params.append(user_id)
        elif filter_type == "connections" and user_id:
            where += """
                AND p.user_id IN (
                    SELECT connected_user_id FROM {schema}.user_connections
                    WHERE user_id = %s AND status = 'accepted'
                )
            """.format(schema=DB_SCHEMA)
            params.append(user_id)

        params.extend([limit, offset])

        cursor.execute(f"""
            SELECT p.post_id, p.thread_id, p.content, p.like_count, p.created_at,
                   u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.forum_posts p
            JOIN {DB_SCHEMA}.users u ON p.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE {where}
            ORDER BY p.created_at DESC
            LIMIT %s OFFSET %s
        """, tuple(params))
        posts = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.forum_posts p
            WHERE {where.replace('%s', '%s')}
        """, tuple(params[:-2]) if params else ())
        total = cursor.fetchone()["total"]

        return {
            "success": True,
            "posts": posts,
            "total": total,
            "filter_type": filter_type,
        }
    except Exception as error:
        logger.error(f"Error getting community posts: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_community_feed(user_id: int, cursor: Optional[str] = None,
                       limit: int = 20) -> Dict[str, Any]:
    """
    Get the community feed of a user.

    The feed holds the posts of the user, the posts of the accepted
    connections and the posts that are not attached to a private thread.
    """
    conn = get_db_connection()
    try:
        cursor_obj = conn.cursor(cursor_factory=extras.RealDictCursor)

        params = [user_id, user_id]
        cursor_clause = ""
        if cursor:
            cursor_clause = "AND p.created_at < %s"
            params.append(cursor)

        params.append(limit)

        cursor_obj.execute(f"""
            SELECT p.post_id, p.thread_id, p.content, p.like_count, p.created_at,
                   u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.forum_posts p
            JOIN {DB_SCHEMA}.users u ON p.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE p.is_active = TRUE AND p.is_deleted = FALSE
              AND (
                    p.user_id = %s
                    OR p.user_id IN (
                        SELECT connected_user_id FROM {DB_SCHEMA}.user_connections
                        WHERE user_id = %s AND status = 'accepted'
                    )
              )
              {cursor_clause}
            ORDER BY p.created_at DESC
            LIMIT %s
        """, tuple(params))
        posts = [dict(row) for row in cursor_obj.fetchall()]

        next_cursor = None
        if posts:
            next_cursor = posts[-1]["created_at"].isoformat() if posts[-1]["created_at"] else None

        return {
            "success": True,
            "posts": posts,
            "total": len(posts),
            "cursor": next_cursor,
            "has_more": len(posts) == limit,
        }
    except Exception as error:
        logger.error(f"Error getting community feed: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_community_users(filter_type: str = "all",
                        search_query: Optional[str] = None,
                        limit: int = 20, offset: int = 0) -> Dict[str, Any]:
    """Get the members of the community."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        where = "u.is_active = TRUE AND u.is_deleted = FALSE"
        params = []

        if search_query:
            where += " AND (u.username ILIKE %s OR u.email ILIKE %s)"
            params.extend([f"%{search_query}%", f"%{search_query}%"])

        if filter_type == "admins":
            where += " AND u.is_admin = TRUE"
        elif filter_type == "students":
            where += " AND u.is_admin = FALSE"

        params.extend([limit, offset])

        cursor.execute(f"""
            SELECT u.id, u.user_id, u.username, u.email, u.is_admin, u.admin_role,
                   u.created_at, up.first_name, up.last_name, up.avatar_url, up.bio
            FROM {DB_SCHEMA}.users u
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE {where}
            ORDER BY u.created_at DESC
            LIMIT %s OFFSET %s
        """, tuple(params))
        users = [dict(row) for row in cursor.fetchall()]

        return {
            "success": True,
            "users": users,
            "total": len(users),
            "filter_type": filter_type,
        }
    except Exception as error:
        logger.error(f"Error getting community users: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def _content_type_for_vote(target_type: str, target_id: str) -> str:
    """
    Get the content type of a reaction target.

    The database only accepts a fixed set of content types.
    """
    mapping = {
        "post": "forum_post",
        "forum_post": "forum_post",
        "thread": "forum_thread",
        "forum_thread": "forum_thread",
        "comment": "content_comment",
        "content_comment": "content_comment",
        "peer_review_feedback": "peer_review_feedback",
    }

    if target_type in mapping:
        return mapping[target_type]

    return _content_type_for_comment(target_id)


def toggle_reaction(user_id: int, target_id: str, target_type: str,
                    reaction_type: str = "like") -> Dict[str, Any]:
    """
    Toggle a reaction on a piece of content.

    A second call with the same reaction removes it.
    """
    if not target_id or not str(target_id).strip():
        return {"success": False, "error": "target_id is required"}

    vote_type = 1 if reaction_type in ("like", "upvote", "1") else -1
    content_type = _content_type_for_vote(target_type, target_id)

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT upvote_id FROM {DB_SCHEMA}.content_upvotes
            WHERE user_id = %s AND content_id = %s AND content_type = %s
        """, (user_id, target_id, content_type))
        existing = cursor.fetchone()

        if existing:
            cursor.execute(f"""
                DELETE FROM {DB_SCHEMA}.content_upvotes WHERE upvote_id = %s
            """, (existing["upvote_id"],))
            conn.commit()
            return {
                "success": True,
                "reaction": "removed",
                "reaction_type": reaction_type,
                "target_id": target_id,
                "target_type": target_type,
                "active": False,
            }

        upvote_id = generate_id("upvote")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.content_upvotes
            (upvote_id, user_id, content_id, content_type, vote_type)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING upvote_id
        """, (upvote_id, user_id, target_id, content_type, vote_type))
        created = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "reaction": "added",
            "reaction_type": reaction_type,
            "upvote_id": created["upvote_id"],
            "target_id": target_id,
            "target_type": target_type,
            "active": True,
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error toggling reaction: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_trending_content(category: Optional[str] = None,
                         limit: int = 20) -> Dict[str, Any]:
    """Get the content with the most engagement."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        params = []
        category_clause = ""
        if category:
            category_clause = "AND c.category = %s"
            params.append(category)

        params.append(limit)

        cursor.execute(f"""
            SELECT c.concept_id, c.name, c.category, c.difficulty_level, c.description,
                   COUNT(DISTINCT cm.comment_id) AS comment_count,
                   COUNT(DISTINCT cu.upvote_id) AS vote_count
            FROM {DB_SCHEMA}.concepts c
            LEFT JOIN {DB_SCHEMA}.content_comments cm
                   ON cm.content_id = c.concept_id AND cm.content_type = 'concept'
                      AND cm.is_active = TRUE AND cm.is_deleted = FALSE
            LEFT JOIN {DB_SCHEMA}.content_upvotes cu
                   ON cu.content_id = c.concept_id AND cu.content_type = 'concept'
            WHERE c.is_deleted = FALSE {category_clause}
            GROUP BY c.concept_id, c.name, c.category, c.difficulty_level, c.description
            ORDER BY (COUNT(DISTINCT cm.comment_id) + COUNT(DISTINCT cu.upvote_id)) DESC
            LIMIT %s
        """, tuple(params))
        trending = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total_posts FROM {DB_SCHEMA}.forum_posts
            WHERE is_active = TRUE AND is_deleted = FALSE
        """)
        total_posts = cursor.fetchone()["total_posts"]

        for entry in trending:
            entry["post_count"] = 0

        return {
            "success": True,
            "trending": trending,
            "total": len(trending),
            "total_posts": total_posts,
            "category": category,
        }
    except Exception as error:
        logger.error(f"Error getting trending content: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_community_analytics(timeframe: str = "week",
                            user_id: Optional[int] = None) -> Dict[str, Any]:
    """Get the activity numbers of the community."""
    intervals = {
        "day": 1,
        "week": 7,
        "month": 30,
        "year": 365,
    }
    interval = intervals.get(timeframe, intervals["week"])

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        # The interval is interpolated because it comes from a fixed set of
        # values. Only the user filter uses a placeholder.
        params = []
        user_clause = ""
        if user_id:
            user_clause = "AND user_id = %s"
            params.append(user_id)

        cursor.execute(f"""
            SELECT COUNT(*) AS total_posts FROM {DB_SCHEMA}.forum_posts
            WHERE created_at >= CURRENT_TIMESTAMP - INTERVAL '{interval} days' {user_clause}
        """, tuple(params))
        total_posts = cursor.fetchone()["total_posts"]

        cursor.execute(f"""
            SELECT COUNT(*) AS total_comments FROM {DB_SCHEMA}.content_comments
            WHERE created_at >= CURRENT_TIMESTAMP - INTERVAL '{interval} days'
        """)
        total_comments = cursor.fetchone()["total_comments"]

        cursor.execute(f"""
            SELECT COUNT(*) AS total_users FROM {DB_SCHEMA}.users
            WHERE created_at >= CURRENT_TIMESTAMP - INTERVAL '{interval} days'
        """)
        total_users = cursor.fetchone()["total_users"]

        cursor.execute(f"""
            SELECT COUNT(*) AS total_reactions FROM {DB_SCHEMA}.content_upvotes
            WHERE created_at >= CURRENT_TIMESTAMP - INTERVAL '{interval} days'
        """)
        total_reactions = cursor.fetchone()["total_reactions"]

        cursor.execute(f"""
            SELECT COUNT(*) AS total_members FROM {DB_SCHEMA}.users
            WHERE is_active = TRUE AND is_deleted = FALSE
        """)
        total_members = cursor.fetchone()["total_members"]

        return {
            "success": True,
            "analytics": {
                "timeframe": timeframe,
                "total_posts": total_posts,
                "total_comments": total_comments,
                "total_users": total_users,
                "total_members": total_members,
                "total_reactions": total_reactions,
                "engagement_rate": round(total_reactions / total_members, 2) if total_members else 0,
            },
        }
    except Exception as error:
        logger.error(f"Error getting community analytics: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()

def get_thread_messages(thread_id: str, limit: int = 50,
                        offset: int = 0) -> Dict[str, Any]:
    """
    Get the messages of a discussion thread.

    The messages are the posts that belong to the thread, ordered by the time
    they were written.
    """
    if not thread_id or not str(thread_id).strip():
        return {"success": False, "error": "thread_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT t.thread_id, t.title, t.content AS thread_content,
                   t.view_count, t.reply_count, t.created_at
            FROM {DB_SCHEMA}.forum_threads t
            WHERE t.thread_id = %s AND t.is_active = TRUE AND t.is_deleted = FALSE
        """, (thread_id,))
        thread = cursor.fetchone()

        if thread is None:
            return {"success": False, "error": "Thread not found"}

        cursor.execute(f"""
            SELECT p.post_id, p.content, p.like_count, p.is_accepted_answer,
                   p.created_at, u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.forum_posts p
            JOIN {DB_SCHEMA}.users u ON p.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE p.thread_id = %s AND p.is_active = TRUE AND p.is_deleted = FALSE
            ORDER BY p.created_at ASC
            LIMIT %s OFFSET %s
        """, (thread_id, limit, offset))
        messages = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.forum_posts
            WHERE thread_id = %s AND is_active = TRUE AND is_deleted = FALSE
        """, (thread_id,))
        total = cursor.fetchone()["total"]

        return {
            "success": True,
            "thread": dict(thread),
            "messages": messages,
            "total": total,
            "thread_id": thread_id,
        }
    except Exception as error:
        logger.error(f"Error getting thread messages: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()

# ==============================================================================
# COMMUNITY FOLLOWING AND REACTIONS
# ==============================================================================


def follow_user(user_id: int, target_user_id: int) -> Dict[str, Any]:
    """
    Follow another user.

    A second call with the same target is accepted and does not create a
    duplicate connection.
    """
    if target_user_id is None:
        return {"success": False, "error": "target_user_id is required"}

    if int(target_user_id) == int(user_id):
        return {"success": False, "error": "A user cannot follow themselves"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT 1 FROM {DB_SCHEMA}.users
            WHERE id = %s AND is_active = TRUE AND is_deleted = FALSE
        """, (target_user_id,))
        if cursor.fetchone() is None:
            return {"success": False, "error": "User not found"}

        cursor.execute(f"""
            SELECT connection_id, status FROM {DB_SCHEMA}.user_connections
            WHERE user_id = %s AND connected_user_id = %s
        """, (user_id, target_user_id))
        existing = cursor.fetchone()

        if existing:
            cursor.execute(f"""
                UPDATE {DB_SCHEMA}.user_connections
                SET status = 'accepted', updated_at = CURRENT_TIMESTAMP
                WHERE connection_id = %s
            """, (existing["connection_id"],))
            conn.commit()
            return {
                "success": True,
                "following": True,
                "connection_id": existing["connection_id"],
                "target_user_id": target_user_id,
                "message": "Already following this user",
            }

        connection_id = generate_id("conn")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.user_connections
            (connection_id, user_id, connected_user_id, status)
            VALUES (%s, %s, %s, 'accepted')
            RETURNING connection_id
        """, (connection_id, user_id, target_user_id))
        created = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "following": True,
            "connection_id": created["connection_id"],
            "target_user_id": target_user_id,
            "message": "User followed successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error following user: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def unfollow_user(user_id: int, target_user_id: int) -> Dict[str, Any]:
    """Stop following another user."""
    if target_user_id is None:
        return {"success": False, "error": "target_user_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT connection_id FROM {DB_SCHEMA}.user_connections
            WHERE user_id = %s AND connected_user_id = %s
        """, (user_id, target_user_id))
        existing = cursor.fetchone()

        if existing is None:
            return {
                "success": True,
                "following": False,
                "target_user_id": target_user_id,
                "message": "Not following this user",
            }

        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.user_connections
            SET status = 'blocked', updated_at = CURRENT_TIMESTAMP
            WHERE connection_id = %s
        """, (existing["connection_id"],))
        conn.commit()

        return {
            "success": True,
            "following": False,
            "connection_id": existing["connection_id"],
            "target_user_id": target_user_id,
            "message": "User unfollowed successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error unfollowing user: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def check_follow_status(user_id: int, target_user_id: int) -> Dict[str, Any]:
    """Check whether a user follows another user."""
    if target_user_id is None:
        return {"success": False, "error": "target_user_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT status FROM {DB_SCHEMA}.user_connections
            WHERE user_id = %s AND connected_user_id = %s
        """, (user_id, target_user_id))
        row = cursor.fetchone()

        following = bool(row and row["status"] == "accepted")

        return {
            "success": True,
            "following": following,
            "status": row["status"] if row else None,
            "target_user_id": target_user_id,
        }
    except Exception as error:
        logger.error(f"Error checking follow status: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_followers(user_id: int, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
    """Get the users that follow a user."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT u.id, u.user_id, u.username, up.first_name, up.last_name, up.avatar_url,
                   uc.created_at
            FROM {DB_SCHEMA}.user_connections uc
            JOIN {DB_SCHEMA}.users u ON uc.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE uc.connected_user_id = %s AND uc.status = 'accepted'
            ORDER BY uc.created_at DESC
            LIMIT %s OFFSET %s
        """, (user_id, limit, offset))
        followers = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.user_connections
            WHERE connected_user_id = %s AND status = 'accepted'
        """, (user_id,))
        total = cursor.fetchone()["total"]

        return {
            "success": True,
            "followers": followers,
            "total": total,
            "user_id": user_id,
        }
    except Exception as error:
        logger.error(f"Error getting followers: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_following(user_id: int, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
    """Get the users that a user follows."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT u.id, u.user_id, u.username, up.first_name, up.last_name, up.avatar_url,
                   uc.created_at
            FROM {DB_SCHEMA}.user_connections uc
            JOIN {DB_SCHEMA}.users u ON uc.connected_user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE uc.user_id = %s AND uc.status = 'accepted'
            ORDER BY uc.created_at DESC
            LIMIT %s OFFSET %s
        """, (user_id, limit, offset))
        following = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.user_connections
            WHERE user_id = %s AND status = 'accepted'
        """, (user_id,))
        total = cursor.fetchone()["total"]

        return {
            "success": True,
            "following": following,
            "total": total,
            "user_id": user_id,
        }
    except Exception as error:
        logger.error(f"Error getting following: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_reactions(target_id: str, target_type: str,
                  limit: int = 50, offset: int = 0) -> Dict[str, Any]:
    """Get the reactions of a piece of content."""
    if not target_id or not str(target_id).strip():
        return {"success": False, "error": "target_id is required"}

    content_type = _content_type_for_vote(target_type, target_id)

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT cu.upvote_id, cu.vote_type, cu.created_at,
                   u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.content_upvotes cu
            JOIN {DB_SCHEMA}.users u ON cu.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE cu.content_id = %s AND cu.content_type = %s
            ORDER BY cu.created_at DESC
            LIMIT %s OFFSET %s
        """, (target_id, content_type, limit, offset))
        reactions = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN vote_type = 1 THEN 1 ELSE 0 END), 0) AS likes,
                   COALESCE(SUM(CASE WHEN vote_type = -1 THEN 1 ELSE 0 END), 0) AS dislikes
            FROM {DB_SCHEMA}.content_upvotes
            WHERE content_id = %s AND content_type = %s
        """, (target_id, content_type))
        counts = cursor.fetchone()

        return {
            "success": True,
            "reactions": reactions,
            "total": counts["total"],
            "likes": counts["likes"],
            "dislikes": counts["dislikes"],
            "target_id": target_id,
            "target_type": target_type,
        }
    except Exception as error:
        logger.error(f"Error getting reactions: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


# ==============================================================================
# DIRECT MESSAGES
# ==============================================================================


def get_message_threads(user_id: int, limit: int = 50,
                        offset: int = 0) -> Dict[str, Any]:
    """Get the direct message threads of a user."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT u.id, u.user_id, u.username, up.first_name, up.last_name, up.avatar_url,
                   MAX(dm.created_at) AS last_message_at,
                   COUNT(dm.message_id) AS message_count
            FROM {DB_SCHEMA}.direct_messages dm
            JOIN {DB_SCHEMA}.users u
                   ON u.id = CASE WHEN dm.sender_id = %(user_id)s
                                 THEN dm.recipient_id ELSE dm.sender_id END
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE dm.sender_id = %(user_id)s OR dm.recipient_id = %(user_id)s
            GROUP BY u.id, u.user_id, u.username, up.first_name, up.last_name, up.avatar_url
            ORDER BY last_message_at DESC
            LIMIT %(limit)s OFFSET %(offset)s
        """, {"user_id": user_id, "limit": limit, "offset": offset})
        threads = [dict(row) for row in cursor.fetchall()]

        return {
            "success": True,
            "threads": threads,
            "total": len(threads),
        }
    except Exception as error:
        logger.error(f"Error getting message threads: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_messages_with_user(user_id: int, recipient_id: int, limit: int = 50,
                           offset: int = 0) -> Dict[str, Any]:
    """Get the direct messages exchanged with another user."""
    if recipient_id is None:
        return {"success": False, "error": "recipient_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT dm.message_id, dm.content, dm.is_read, dm.read_at, dm.created_at,
                   dm.sender_id, u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.direct_messages dm
            JOIN {DB_SCHEMA}.users u ON dm.sender_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE (dm.sender_id = %s AND dm.recipient_id = %s)
               OR (dm.sender_id = %s AND dm.recipient_id = %s)
            ORDER BY dm.created_at ASC
            LIMIT %s OFFSET %s
        """, (user_id, recipient_id, recipient_id, user_id, limit, offset))
        messages = [dict(row) for row in cursor.fetchall()]

        return {
            "success": True,
            "messages": messages,
            "total": len(messages),
            "recipient_id": recipient_id,
        }
    except Exception as error:
        logger.error(f"Error getting messages with user: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def send_direct_message(user_id: int, recipient_id: int,
                         content: str) -> Dict[str, Any]:
    """Send a direct message to another user."""
    if recipient_id is None:
        return {"success": False, "error": "recipient_id is required"}

    if not content or not content.strip():
        return {"success": False, "error": "Message content is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT id FROM {DB_SCHEMA}.users
            WHERE id = %s AND is_active = TRUE AND is_deleted = FALSE
        """, (recipient_id,))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Recipient not found"}

        message_id = generate_id("dm")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.direct_messages
            (message_id, sender_id, recipient_id, content, is_read)
            VALUES (%s, %s, %s, %s, FALSE)
            RETURNING message_id, created_at
        """, (message_id, user_id, recipient_id, content.strip()))
        created = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "message_id": created["message_id"],
            "recipient_id": recipient_id,
            "created_at": created["created_at"],
            "message": "Message sent successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error sending direct message: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()

# ==============================================================================
# STUDY GROUPS
# ==============================================================================


def create_study_group_event(user_id: int, group_id: str, title: str,
                             description: str = "", event_time: str = "",
                             duration_minutes: int = 60) -> Dict[str, Any]:
    """Schedule an event for a study group."""
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    if not title or not str(title).strip():
        return {"success": False, "error": "title is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT group_id FROM {DB_SCHEMA}.study_groups
            WHERE group_id = %s AND is_active = TRUE AND is_deleted = FALSE
        """, (group_id,))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Study group not found"}

        cursor.execute(f"""
            SELECT 1 FROM {DB_SCHEMA}.study_group_members
            WHERE group_id = %s AND user_id = %s
        """, (group_id, user_id))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Only group members can create events"}

        event_id = generate_id("event")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_events
            (event_id, group_id, title, description, event_time, duration_minutes, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING event_id, created_at
        """, (event_id, group_id, title.strip(), description or None,
              event_time or datetime.utcnow().isoformat(), duration_minutes, user_id))
        created = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "event_id": created["event_id"],
            "group_id": group_id,
            "title": title,
            "event_time": event_time,
            "duration_minutes": duration_minutes,
            "created_at": created["created_at"],
            "message": "Study group event created successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error creating study group event: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_study_group_events(group_id: str, limit: int = 20,
                           offset: int = 0) -> Dict[str, Any]:
    """Get the events of a study group."""
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT e.event_id, e.group_id, e.title, e.description, e.event_time,
                   e.duration_minutes, e.is_cancelled, e.created_at,
                   u.username, up.first_name, up.last_name
            FROM {DB_SCHEMA}.study_group_events e
            JOIN {DB_SCHEMA}.users u ON e.created_by = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE e.group_id = %s
            ORDER BY e.event_time ASC
            LIMIT %s OFFSET %s
        """, (group_id, limit, offset))
        events = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.study_group_events
            WHERE group_id = %s
        """, (group_id,))
        total = cursor.fetchone()["total"]

        return {
            "success": True,
            "events": events,
            "total": total,
            "group_id": group_id,
        }
    except Exception as error:
        logger.error(f"Error getting study group events: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_study_group_members(group_id: str, limit: int = 50,
                           offset: int = 0) -> Dict[str, Any]:
    """Get the members of a study group."""
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT m.membership_id, m.role, m.joined_at, m.last_active_at,
                   u.id, u.user_id, u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.study_group_members m
            JOIN {DB_SCHEMA}.users u ON m.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE m.group_id = %s
            ORDER BY m.joined_at ASC
            LIMIT %s OFFSET %s
        """, (group_id, limit, offset))
        members = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.study_group_members
            WHERE group_id = %s
        """, (group_id,))
        total = cursor.fetchone()["total"]

        return {
            "success": True,
            "members": members,
            "total": total,
            "group_id": group_id,
        }
    except Exception as error:
        logger.error(f"Error getting study group members: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def invite_to_study_group(inviter_id: int, group_id: str,
                          invitee_id: int) -> Dict[str, Any]:
    """
    Invite a user to a study group.

    The invitation is recorded as a membership with the role of an invitee, so
    the group roster shows who was invited.
    """
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    if invitee_id is None:
        return {"success": False, "error": "invitee_id is required"}

    if int(invitee_id) == int(inviter_id):
        return {"success": False, "error": "A user cannot invite themselves"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT group_id, max_members FROM {DB_SCHEMA}.study_groups
            WHERE group_id = %s AND is_active = TRUE AND is_deleted = FALSE
        """, (group_id,))
        group = cursor.fetchone()

        if group is None:
            return {"success": False, "error": "Study group not found"}

        cursor.execute(f"""
            SELECT 1 FROM {DB_SCHEMA}.users
            WHERE id = %s AND is_active = TRUE AND is_deleted = FALSE
        """, (invitee_id,))
        if cursor.fetchone() is None:
            return {"success": False, "error": "Invitee not found"}

        cursor.execute(f"""
            SELECT 1 FROM {DB_SCHEMA}.study_group_members
            WHERE group_id = %s AND user_id = %s
        """, (group_id, invitee_id))
        if cursor.fetchone() is not None:
            return {
                "success": True,
                "invited": False,
                "group_id": group_id,
                "invitee_id": invitee_id,
                "message": "This user is already a member of the group",
            }

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.study_group_members
            WHERE group_id = %s
        """, (group_id,))
        member_count = cursor.fetchone()["total"]

        max_members = group.get("max_members") or 0
        if max_members and member_count >= max_members:
            return {"success": False, "error": "The study group is full"}

        membership_id = generate_id("member")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.study_group_members
            (membership_id, group_id, user_id, role, joined_at)
            VALUES (%s, %s, %s, 'member', CURRENT_TIMESTAMP)
            RETURNING membership_id
        """, (membership_id, group_id, invitee_id))
        created = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "invited": True,
            "membership_id": created["membership_id"],
            "group_id": group_id,
            "invitee_id": invitee_id,
            "inviter_id": inviter_id,
            "message": "User invited to the study group successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error inviting to study group: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def leave_study_group(user_id: int, group_id: str) -> Dict[str, Any]:
    """Leave a study group."""
    if not group_id or not str(group_id).strip():
        return {"success": False, "error": "group_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT membership_id FROM {DB_SCHEMA}.study_group_members
            WHERE group_id = %s AND user_id = %s
        """, (group_id, user_id))
        existing = cursor.fetchone()

        if existing is None:
            return {
                "success": True,
                "left": False,
                "group_id": group_id,
                "message": "Not a member of this study group",
            }

        cursor.execute(f"""
            DELETE FROM {DB_SCHEMA}.study_group_members WHERE membership_id = %s
        """, (existing["membership_id"],))
        conn.commit()

        return {
            "success": True,
            "left": True,
            "group_id": group_id,
            "message": "Study group left successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error leaving study group: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


# ==============================================================================
# MENTORSHIP
# ==============================================================================


def get_mentors(limit: int = 20, offset: int = 0) -> Dict[str, Any]:
    """Get the mentors that are available."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT mp.user_id AS mentor_user_id, mp.expertise_areas, mp.years_experience,
                   mp.teaching_style, mp.bio, mp.availability_hours, mp.max_mentees,
                   mp.current_mentees_count, mp.total_sessions_completed, mp.average_rating,
                   u.username, up.first_name, up.last_name, up.avatar_url
            FROM {DB_SCHEMA}.mentorship_profiles mp
            JOIN {DB_SCHEMA}.users u ON mp.user_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE mp.is_available = TRUE AND mp.is_deleted = FALSE
              AND u.is_active = TRUE AND u.is_deleted = FALSE
            ORDER BY mp.average_rating DESC NULLS LAST, mp.years_experience DESC
            LIMIT %s OFFSET %s
        """, (limit, offset))
        mentors = [dict(row) for row in cursor.fetchall()]

        return {
            "success": True,
            "mentors": mentors,
            "total": len(mentors),
        }
    except Exception as error:
        logger.error(f"Error getting mentors: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_my_mentor_requests(user_id: int, status: str = "",
                            limit: int = 20, offset: int = 0) -> Dict[str, Any]:
    """Get the mentorship requests that a user sent."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        where = "mr.mentee_id = %s"
        params = [user_id]

        if status:
            where += " AND mr.status = %s"
            params.append(status)

        params.extend([limit, offset])

        cursor.execute(f"""
            SELECT mr.request_id, mr.mentor_id, mr.status, mr.topic, mr.goals,
                   mr.preferred_schedule, mr.message, mr.requested_at, mr.responded_at,
                   u.username AS mentor_username, up.first_name AS mentor_first_name,
                   up.last_name AS mentor_last_name
            FROM {DB_SCHEMA}.mentorship_requests mr
            JOIN {DB_SCHEMA}.users u ON mr.mentor_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE {where}
            ORDER BY mr.requested_at DESC
            LIMIT %s OFFSET %s
        """, tuple(params))
        requests = [dict(row) for row in cursor.fetchall()]

        return {
            "success": True,
            "requests": requests,
            "total": len(requests),
            "status": status,
        }
    except Exception as error:
        logger.error(f"Error getting own mentor requests: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def get_received_mentor_requests(mentor_id: int, status: str = "",
                                 limit: int = 20, offset: int = 0) -> Dict[str, Any]:
    """Get the mentorship requests that a mentor received."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        where = "mr.mentor_id = %s"
        params = [mentor_id]

        if status:
            where += " AND mr.status = %s"
            params.append(status)

        params.extend([limit, offset])

        cursor.execute(f"""
            SELECT mr.request_id, mr.mentee_id, mr.status, mr.topic, mr.goals,
                   mr.preferred_schedule, mr.message, mr.requested_at, mr.responded_at,
                   u.username AS mentee_username, up.first_name AS mentee_first_name,
                   up.last_name AS mentee_last_name
            FROM {DB_SCHEMA}.mentorship_requests mr
            JOIN {DB_SCHEMA}.users u ON mr.mentee_id = u.id
            LEFT JOIN {DB_SCHEMA}.user_profile up ON u.id = up.user_id
            WHERE {where}
            ORDER BY mr.requested_at DESC
            LIMIT %s OFFSET %s
        """, tuple(params))
        requests = [dict(row) for row in cursor.fetchall()]

        return {
            "success": True,
            "requests": requests,
            "total": len(requests),
            "status": status,
        }
    except Exception as error:
        logger.error(f"Error getting received mentor requests: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


# ==============================================================================
# PEER REVIEW
# ==============================================================================


def accept_review_assignment(user_id: int, assignment_id: str) -> Dict[str, Any]:
    """Accept a peer review assignment."""
    if not assignment_id or not str(assignment_id).strip():
        return {"success": False, "error": "assignment_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT assignment_id, status, reviewer_id FROM {DB_SCHEMA}.peer_review_assignments
            WHERE assignment_id = %s
        """, (assignment_id,))
        assignment = cursor.fetchone()

        if assignment is None:
            return {"success": False, "error": "Assignment not found"}

        if int(assignment["reviewer_id"]) != int(user_id):
            return {"success": False, "error": "This assignment belongs to another reviewer"}

        if assignment["status"] not in ("assigned", "declined"):
            return {
                "success": False,
                "error": f"Assignment cannot be accepted from status '{assignment['status']}'",
            }

        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.peer_review_assignments
            SET status = 'in_progress', assigned_at = CURRENT_TIMESTAMP
            WHERE assignment_id = %s
            RETURNING assignment_id, status
        """, (assignment_id,))
        updated = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "assignment_id": updated["assignment_id"],
            "status": updated["status"],
            "message": "Review assignment accepted successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error accepting review assignment: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def complete_review_assignment(user_id: int, assignment_id: str,
                              review_content: str, rating: int = 0,
                              feedback: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Complete a peer review assignment.

    The review is stored with the feedback and the assignment is closed.
    """
    if not assignment_id or not str(assignment_id).strip():
        return {"success": False, "error": "assignment_id is required"}

    feedback = feedback or {}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT assignment_id, status, reviewer_id, submission_id
            FROM {DB_SCHEMA}.peer_review_assignments
            WHERE assignment_id = %s
        """, (assignment_id,))
        assignment = cursor.fetchone()

        if assignment is None:
            return {"success": False, "error": "Assignment not found"}

        if int(assignment["reviewer_id"]) != int(user_id):
            return {"success": False, "error": "This assignment belongs to another reviewer"}

        feedback_id = generate_id("feedback")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.peer_review_feedback
            (feedback_id, assignment_id, submission_id, reviewer_id, overall_rating,
             strengths, improvements, comments, is_approved)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)
            RETURNING feedback_id, created_at
        """, (feedback_id, assignment_id, assignment["submission_id"], user_id,
              rating or None,
              feedback.get("strengths"),
              feedback.get("improvements"),
              review_content or feedback.get("comments")))
        created = cursor.fetchone()

        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.peer_review_assignments
            SET status = 'completed', completed_at = CURRENT_TIMESTAMP
            WHERE assignment_id = %s
            RETURNING status
        """, (assignment_id,))
        updated = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "feedback_id": created["feedback_id"],
            "assignment_id": assignment_id,
            "status": updated["status"],
            "rating": rating,
            "created_at": created["created_at"],
            "message": "Review completed successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error completing review assignment: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


# ==============================================================================
# MODERATION
# ==============================================================================


def dismiss_moderation_report(moderator_id: int, report_id: str,
                              reason: str = "") -> Dict[str, Any]:
    """Dismiss a report that is held in the moderation queue."""
    if not report_id or not str(report_id).strip():
        return {"success": False, "error": "report_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT queue_id, content_id, content_type, report_id, status
            FROM {DB_SCHEMA}.moderation_queue
            WHERE queue_id = %s
        """, (report_id,))
        queued = cursor.fetchone()

        if queued is None:
            cursor.execute(f"""
                SELECT queue_id, content_id, content_type, report_id, status
                FROM {DB_SCHEMA}.moderation_queue
                WHERE report_id::text = %s
            """, (report_id,))
            queued = cursor.fetchone()

        if queued is None:
            return {"success": False, "error": "Report not found"}

        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.moderation_queue
            SET status = 'resolved', resolved_at = CURRENT_TIMESTAMP,
                resolution_summary = %s
            WHERE queue_id = %s
            RETURNING queue_id, status
        """, (reason or "Dismissed by a moderator", queued["queue_id"]))
        updated = cursor.fetchone()

        action_id = generate_id("mod")
        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.moderation_actions
            (action_id, moderator_id, content_id, content_type, action_type, reason, notes)
            VALUES (%s, %s, %s, %s, 'report_dismissed', %s, %s)
            RETURNING action_id
        """, (action_id, moderator_id, queued["content_id"], queued["content_type"],
              reason or "Dismissed by a moderator", reason or None))
        action = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "queue_id": updated["queue_id"],
            "status": updated["status"],
            "action_id": action["action_id"],
            "report_id": report_id,
            "message": "Report dismissed successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error dismissing moderation report: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()
