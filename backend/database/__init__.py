"""
Database Initialization and Export
Connects the fixed PostgresManager and Neo4jManager to the rest of the app.
"""
import os
import sys
import logging
import uuid
from typing import Any, Dict

from psycopg2 import extras

# Ensure backend directory is in path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

# --- CRITICAL: Import the FIXED managers from the separate files ---
# This pulls in the type-casting fix for Postgres and transaction handling for Neo4j
from .postgres_manager import PostgresManager, get_postgres_manager
from .neo4j_manager import Neo4jManager, neo4j_manager

# Set up logging
logger = logging.getLogger(__name__)
DB_SCHEMA = os.getenv("DB_SCHEMA", "jeseci_academy")

# =============================================================================
# Dual Write Manager (Syncs Postgres <-> Neo4j)
# =============================================================================
class DualWriteManager:
    """
    Manages dual-write operations to both PostgreSQL and Neo4j.
    Uses the robust singleton instances from the separate modules.
    """
    
    def __init__(self):
        # The service has to import without a reachable database so that it can
        # report a degraded health state instead of failing to start.
        try:
            self.pg_manager = get_postgres_manager()
        except Exception as error:
            logger.error(f"PostgreSQL manager unavailable at startup: {error}")
            self.pg_manager = None
        self.neo4j_manager = neo4j_manager
    
    def sync_concept_to_neo4j(self, concept_id: str, name: str, display_name: str, 
                               category: str, difficulty_level: str, description: str = ""):
        query = """
        MERGE (c:Concept {concept_id: $concept_id})
        SET c.name = $name,
            c.display_name = $display_name,
            c.category = $category,
            c.difficulty_level = $difficulty_level,
            c.description = $description,
            c.updated_at = timestamp()
        RETURN c
        """
        return self.neo4j_manager.execute_write(query, {
            "concept_id": concept_id,
            "name": name,
            "display_name": display_name,
            "category": category,
            "difficulty_level": difficulty_level,
            "description": description
        })
    
    def create_concept_relationship(self, source_id: str, target_id: str, 
                                     relationship_type: str, strength: int = 1):
        query = f"""
        MATCH (a:Concept {{concept_id: $source_id}})
        MATCH (b:Concept {{concept_id: $target_id}})
        MERGE (a)-[r:{relationship_type}]->(b)
        SET r.strength = $strength,
            r.created_at = timestamp()
        RETURN a.name, type(r), b.name
        """
        return self.neo4j_manager.execute_write(query, {
            "source_id": source_id,
            "target_id": target_id,
            "strength": strength
        })
    
    def get_learning_recommendations(self, user_id: str, completed_concept_ids: list, limit: int = 5):
        query = """
        MATCH (c:Concept)
        WHERE NOT c.concept_id IN $completed_ids
        OPTIONAL MATCH (c)-[:PREREQUISITE|RELATED_TO]->(prereq:Concept)
        WITH c, COUNT(prereq) as prereq_count
        WHERE prereq_count = 0 OR prereq_count <= 2
        RETURN c.concept_id AS id, c.name AS name, c.display_name AS display_name,
               c.category AS category, c.difficulty_level AS difficulty,
               c.description AS description
        LIMIT $limit
        """
        return self.neo4j_manager.execute_query(query, {
            "completed_ids": completed_concept_ids,
            "limit": limit
        })

    def get_concept_graph(self, concept_id: str, depth: int = 2):
        query = f"""
        MATCH path = (c:Concept {{concept_id: $concept_id}})-[*1..{depth}]-(related:Concept)
        WITH c, collect(DISTINCT related) as neighbors
        RETURN c,
               [n IN neighbors | {{id: n.concept_id, name: n.name, 
                   display_name: n.display_name, category: n.category}}] as related
        """
        return self.neo4j_manager.execute_query(query, {"concept_id": concept_id})

# Create global instance
dual_write_manager = DualWriteManager()

# =============================================================================
# Global Accessor Functions (Backward Compatibility)
# =============================================================================

# Alias the new classes to match old names if needed
PostgresConnectionManager = PostgresManager
Neo4jConnectionManager = Neo4jManager

def get_db_connection():
    """
    Borrow a connection from the pool.

    The returned wrapper returns the connection to the pool when it is closed
    and rolls back any open transaction first. A connection that is closed
    directly, or that is returned while it still holds a transaction, is
    dropped from the pool, which drains the pool within a few dozen requests.
    """
    return get_postgres_manager().get_connection()

def get_dual_write_manager():
    return dual_write_manager




def store_contact_message(contact_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Store a contact form message.

    The message is kept in the contact messages table so that the
    administrators can read and answer it.
    """
    if not contact_data:
        return {"success": False, "error": "Contact data is required"}

    if not contact_data.get("email"):
        return {"success": False, "error": "An email address is required"}

    if not contact_data.get("message"):
        return {"success": False, "error": "A message is required"}

    message_id = contact_data.get("message_id") or (
        "contact_" + str(uuid.uuid4().hex[:12])
    )

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            INSERT INTO {DB_SCHEMA}.contact_messages
            (message_id, name, email, phone, subject, message, contact_reason,
             status, ip_address, user_agent, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            RETURNING message_id, created_at
        """, (
            message_id,
            contact_data.get("name"),
            contact_data.get("email"),
            contact_data.get("phone") or None,
            contact_data.get("subject"),
            contact_data.get("message"),
            contact_data.get("contact_reason") or "general",
            contact_data.get("status") or "pending",
            contact_data.get("ip_address"),
            contact_data.get("user_agent"),
        ))
        created = cursor.fetchone()

        conn.commit()

        return {
            "success": True,
            "message_id": created["message_id"],
            "created_at": created["created_at"],
            "message": "Contact message stored successfully",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error storing contact message: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()

def _count_graph_concepts() -> int:
    """
    Count the concepts that are held in the graph.

    The learning concepts live in Neo4j, so the graph is asked for the count.
    A graph that is unreachable contributes nothing instead of failing the
    request.
    """
    try:
        rows = neo4j_manager.execute_query(
            "MATCH (c:Concept) RETURN count(c) AS total"
        )
        if rows:
            row = rows[0]
            if isinstance(row, dict):
                return int(row.get("total") or 0)
            return int(row[0] or 0)
    except Exception as error:
        logger.error(f"Error counting the concepts of the graph: {error}")
    return 0


def get_platform_stats() -> Dict[str, Any]:
    """
    Report the size of the platform for the public landing page.

    The counts are read from the platform tables so that the page shows the
    real numbers instead of a placeholder.
    """
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            SELECT
                (SELECT COUNT(*) FROM {DB_SCHEMA}.users
                  WHERE is_deleted = FALSE) AS total_users,
                (SELECT COUNT(*) FROM {DB_SCHEMA}.users
                  WHERE is_deleted = FALSE AND is_active = TRUE) AS active_learners_today,
                (SELECT COUNT(*) FROM {DB_SCHEMA}.concepts
                  WHERE is_deleted = FALSE) AS total_concepts,
                (SELECT COUNT(*) FROM {DB_SCHEMA}.courses
                  WHERE is_deleted = FALSE) AS total_courses,
                (SELECT COUNT(*) FROM {DB_SCHEMA}.learning_paths
                  WHERE is_deleted = FALSE) AS total_learning_paths
        """)

        row = cursor.fetchone() or {}

        conn.commit()

        # The concepts are held in the graph, the relational rows hold the
        # courses and the learning paths.
        total_concepts = _count_graph_concepts() or (row.get("total_concepts") or 0)

        return {
            "success": True,
            "stats": {
                "total_users": row.get("total_users") or 0,
                "active_learners_today": row.get("active_learners_today") or 0,
                "total_concepts": total_concepts,
                "total_courses": row.get("total_courses") or 0,
                "total_learning_paths": row.get("total_learning_paths") or 0,
            },
        }
    except Exception as error:
        if conn:
            conn.rollback()
        logger.error(f"Error retrieving the platform statistics: {error}")
        return {"success": False, "error": str(error)}
    finally:
        if conn:
            conn.close()


def get_contact_messages(options: Dict[str, Any]) -> Dict[str, Any]:
    """
    Return the contact form messages for the administrators.

    The options carry the number of rows to return and the status to filter
    on. The status "all" returns every message regardless of its state.
    """
    if not isinstance(options, dict):
        options = {}

    try:
        limit = int(options.get("limit") or 50)
    except (TypeError, ValueError):
        limit = 50

    if limit < 1:
        limit = 1
    if limit > 500:
        limit = 500

    status = options.get("status") or "all"

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        if status and status.lower() != "all":
            cursor.execute(f"""
                SELECT id, message_id, name, email, phone, subject, message,
                       contact_reason, status, is_read, read_at, responded_at,
                       responded_by, created_at, updated_at
                FROM {DB_SCHEMA}.contact_messages
                WHERE status = %s
                ORDER BY created_at DESC
                LIMIT %s
            """, (status, limit))
        else:
            cursor.execute(f"""
                SELECT id, message_id, name, email, phone, subject, message,
                       contact_reason, status, is_read, read_at, responded_at,
                       responded_by, created_at, updated_at
                FROM {DB_SCHEMA}.contact_messages
                ORDER BY created_at DESC
                LIMIT %s
            """, (limit,))

        messages = [dict(row) for row in cursor.fetchall()]

        cursor.execute(f"""
            SELECT COUNT(*) AS total FROM {DB_SCHEMA}.contact_messages
        """)
        total = cursor.fetchone()["total"]

        cursor.execute(f"""
            SELECT COUNT(*) AS unread FROM {DB_SCHEMA}.contact_messages
            WHERE is_read = FALSE
        """)
        unread_count = cursor.fetchone()["unread"]

        return {
            "success": True,
            "messages": messages,
            "total": total,
            "unread_count": unread_count,
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error retrieving contact messages: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()


def mark_contact_as_read(message_id: str) -> Dict[str, Any]:
    """
    Mark a contact form message as read.

    The message that was read is returned so that the caller can show the
    updated state without reading the message again.
    """
    if not message_id or not str(message_id).strip():
        return {"success": False, "error": "message_id is required"}

    conn = get_db_connection()
    try:
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.contact_messages
            SET is_read = TRUE,
                read_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE message_id = %s
            RETURNING message_id, is_read, read_at, status
        """, (message_id,))
        updated = cursor.fetchone()

        if updated is None:
            conn.rollback()
            return {"success": False, "error": "Contact message not found"}

        conn.commit()

        return {
            "success": True,
            "message_id": updated["message_id"],
            "is_read": updated["is_read"],
            "read_at": updated["read_at"],
            "status": updated["status"],
            "message": "Message marked as read",
        }
    except Exception as error:
        conn.rollback()
        logger.error(f"Error marking contact message as read: {error}")
        return {"success": False, "error": str(error)}
    finally:
        conn.close()

def test_all_connections() -> dict:
    """
    Test the PostgreSQL and Neo4j connections.

    Returns:
        A dictionary with a "postgresql" and a "neo4j" flag.
    """
    results = {"postgresql": False, "neo4j": False}

    try:
        connection = get_postgres_manager().get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            results["postgresql"] = True
        finally:
            connection.close()
    except Exception as error:
        logger.warning(f"PostgreSQL connection test failed: {error}")

    try:
        results["neo4j"] = bool(get_neo4j_manager().connect())
    except Exception as error:
        logger.warning(f"Neo4j connection test failed: {error}")

    return results

def get_neo4j_manager():
    return neo4j_manager

# =============================================================================
# Database Migration Management
# =============================================================================
def run_database_migrations():
    """Run pending SQL migrations"""
    import re
    
    # Path handling to find migrations folder relative to this file
    migrations_dir = os.path.join(os.path.dirname(__file__), 'migrations')
    
    if not os.path.exists(migrations_dir):
        logger.warning(f"Migrations directory not found at {migrations_dir}")
        return False
    
    migration_files = sorted([
        f for f in os.listdir(migrations_dir) 
        if f.endswith('.sql') and re.match(r'^\d+_', f)
    ])
    
    pg_manager = get_postgres_manager()
    conn = pg_manager.get_connection()
    
    try:
        cursor = conn.cursor()
        # Create migrations table
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS {DB_SCHEMA}.schema_migrations (
                id SERIAL PRIMARY KEY,
                migration_name VARCHAR(255) UNIQUE NOT NULL,
                executed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
        
        cursor.execute(f"SELECT migration_name FROM {DB_SCHEMA}.schema_migrations")
        executed = {row[0] for row in cursor.fetchall()}
        
        migrations_run = 0
        for migration_file in migration_files:
            if migration_file not in executed:
                logger.info(f"Running migration: {migration_file}")
                with open(os.path.join(migrations_dir, migration_file), 'r') as f:
                    sql = f.read()
                cursor.execute(sql)
                cursor.execute(f"INSERT INTO {DB_SCHEMA}.schema_migrations (migration_name) VALUES (%s)", (migration_file,))
                conn.commit()
                migrations_run += 1
                
        if migrations_run > 0:
            logger.info(f"Completed {migrations_run} migration(s)")
        else:
            logger.info("No pending migrations - database is up to date")
        
        return True
    except Exception as e:
        logger.error(f"Migration error: {e}")
        if conn: conn.rollback()
        return False
    finally:
        if conn: pg_manager.return_connection(conn)

# Testimonials functionality (Preserving your existing import)
try:
    from testimonials_store import sync_get_approved_testimonials
    def get_approved_testimonials(limit: int = 6, featured_only: bool = False) -> dict:
        return sync_get_approved_testimonials(limit, featured_only)
except ImportError:
    logger.warning("Could not import testimonials_store")

# Export everything
__all__ = [
    'PostgresManager', 'get_postgres_manager', 
    'Neo4jManager', 'neo4j_manager',
    'DualWriteManager', 'dual_write_manager',
    'get_db_connection', 'run_database_migrations'
]

# Auto-run migrations on startup
# ==============================================================================
# ⚠️ CRITICAL: DO NOT UNCOMMENT THE LINES BELOW
# ⚠️ Auto-running migrations here causes a race condition where migrations run
# ⚠️ before the 'users' table is created by initialize_database.py.
# ==============================================================================

# try:
#     run_database_migrations()
# except Exception as e:
#     logger.warning(f"Initial migration attempt deferred: {e}")
