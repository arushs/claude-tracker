"""
Tests for database schema and operations.
"""

import sqlite3
from datetime import datetime
import pytest


class TestSchema:
    """Test that the database schema is correctly defined."""

    def test_sessions_table_exists(self, db_connection):
        """Verify sessions table exists with correct columns."""
        cursor = db_connection.execute(
            "PRAGMA table_info(sessions)"
        )
        columns = {row[1]: row[2] for row in cursor.fetchall()}

        assert "id" in columns
        assert "terminal_target" in columns
        assert "status" in columns
        assert "cwd" in columns
        assert "current_item_id" in columns
        assert "created_at" in columns
        assert "last_seen_at" in columns

    def test_items_table_exists(self, db_connection):
        """Verify items table exists with correct columns."""
        cursor = db_connection.execute(
            "PRAGMA table_info(items)"
        )
        columns = {row[1]: row[2] for row in cursor.fetchall()}

        assert "id" in columns
        assert "type" in columns
        assert "status" in columns
        assert "parent_id" in columns
        assert "claimed_by" in columns
        assert "title" in columns
        assert "description" in columns

    def test_interventions_table_exists(self, db_connection):
        """Verify interventions table exists with correct columns."""
        cursor = db_connection.execute(
            "PRAGMA table_info(interventions)"
        )
        columns = {row[1]: row[2] for row in cursor.fetchall()}

        assert "id" in columns
        assert "session_id" in columns
        assert "item_id" in columns
        assert "notification_type" in columns
        assert "message" in columns
        assert "response" in columns
        assert "resolved_at" in columns

    def test_indexes_exist(self, db_connection):
        """Verify required indexes are created."""
        cursor = db_connection.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        )
        indexes = {row[0] for row in cursor.fetchall()}

        assert "idx_items_status" in indexes
        assert "idx_items_claimed_by" in indexes
        assert "idx_interventions_resolved" in indexes
        assert "idx_sessions_status" in indexes


class TestSessionOperations:
    """Test CRUD operations on sessions."""

    def test_create_session(self, db_connection):
        """Test creating a new session."""
        db_connection.execute("""
            INSERT INTO sessions (id, terminal_target, status, cwd)
            VALUES ('session-001', '%1', 'active', '/home/test')
        """)
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT * FROM sessions WHERE id = 'session-001'"
        )
        session = cursor.fetchone()

        assert session is not None
        assert session["id"] == "session-001"
        assert session["terminal_target"] == "%1"
        assert session["status"] == "active"

    def test_session_status_constraint(self, db_connection):
        """Test that session status is constrained to valid values."""
        with pytest.raises(sqlite3.IntegrityError):
            db_connection.execute("""
                INSERT INTO sessions (id, status)
                VALUES ('bad-session', 'invalid_status')
            """)

    def test_update_session_status(self, db_connection, sample_session):
        """Test updating session status to dead."""
        db_connection.execute("""
            UPDATE sessions SET status = 'dead' WHERE id = ?
        """, (sample_session,))
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT status FROM sessions WHERE id = ?", (sample_session,)
        )
        assert cursor.fetchone()["status"] == "dead"

    def test_session_upsert(self, db_connection):
        """Test insert or update on conflict."""
        # First insert
        db_connection.execute("""
            INSERT INTO sessions (id, terminal_target, status)
            VALUES ('upsert-test', '%1', 'active')
        """)
        db_connection.commit()

        # Upsert with different terminal
        db_connection.execute("""
            INSERT INTO sessions (id, terminal_target, status)
            VALUES ('upsert-test', '%2', 'active')
            ON CONFLICT(id) DO UPDATE SET terminal_target = excluded.terminal_target
        """)
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT terminal_target FROM sessions WHERE id = 'upsert-test'"
        )
        assert cursor.fetchone()["terminal_target"] == "%2"


class TestItemOperations:
    """Test CRUD operations on items."""

    def test_create_item(self, db_connection):
        """Test creating a new item."""
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('research-001', 'research', 'Test Research', 'pending')
        """)
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT * FROM items WHERE id = 'research-001'"
        )
        item = cursor.fetchone()

        assert item is not None
        assert item["type"] == "research"
        assert item["status"] == "pending"

    def test_item_type_constraint(self, db_connection):
        """Test that item type is constrained to valid values."""
        with pytest.raises(sqlite3.IntegrityError):
            db_connection.execute("""
                INSERT INTO items (id, type, title, status)
                VALUES ('bad-item', 'invalid_type', 'Test', 'pending')
            """)

    def test_item_status_constraint(self, db_connection):
        """Test that item status is constrained to valid values."""
        with pytest.raises(sqlite3.IntegrityError):
            db_connection.execute("""
                INSERT INTO items (id, type, title, status)
                VALUES ('bad-item', 'execute', 'Test', 'invalid_status')
            """)

    def test_claim_item(self, db_connection, sample_item, sample_session):
        """Test claiming an item."""
        db_connection.execute("""
            UPDATE items
            SET status = 'claimed',
                claimed_by = ?,
                claimed_at = datetime('now')
            WHERE id = ?
        """, (sample_session, sample_item))
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT status, claimed_by FROM items WHERE id = ?", (sample_item,)
        )
        item = cursor.fetchone()
        assert item["status"] == "claimed"
        assert item["claimed_by"] == sample_session

    def test_complete_item(self, db_connection, sample_item):
        """Test marking an item as completed."""
        db_connection.execute("""
            UPDATE items
            SET status = 'completed', completed_at = datetime('now')
            WHERE id = ?
        """, (sample_item,))
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT status, completed_at FROM items WHERE id = ?", (sample_item,)
        )
        item = cursor.fetchone()
        assert item["status"] == "completed"
        assert item["completed_at"] is not None

    def test_item_parent_relationship(self, db_connection):
        """Test creating items with parent relationships."""
        # Create parent item
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('plan-001', 'plan', 'Parent Plan', 'pending')
        """)

        # Create child items
        db_connection.execute("""
            INSERT INTO items (id, type, title, status, parent_id)
            VALUES ('execute-001', 'execute', 'Child Task 1', 'pending', 'plan-001')
        """)
        db_connection.execute("""
            INSERT INTO items (id, type, title, status, parent_id)
            VALUES ('execute-002', 'execute', 'Child Task 2', 'pending', 'plan-001')
        """)
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT id FROM items WHERE parent_id = 'plan-001'"
        )
        children = cursor.fetchall()
        assert len(children) == 2

    def test_filter_items_by_status(self, db_connection):
        """Test querying items by status."""
        # Create items with different statuses
        for i, status in enumerate(['pending', 'pending', 'in_progress', 'completed']):
            db_connection.execute("""
                INSERT INTO items (id, type, title, status)
                VALUES (?, 'execute', 'Task', ?)
            """, (f"task-{i}", status))
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT COUNT(*) as cnt FROM items WHERE status = 'pending'"
        )
        assert cursor.fetchone()["cnt"] == 2


class TestInterventionOperations:
    """Test CRUD operations on interventions."""

    def test_create_intervention(self, db_connection, sample_session):
        """Test creating a new intervention."""
        db_connection.execute("""
            INSERT INTO interventions (session_id, notification_type, message)
            VALUES (?, 'permission_prompt', 'Do you want to proceed?')
        """, (sample_session,))
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT * FROM interventions WHERE session_id = ?", (sample_session,)
        )
        intervention = cursor.fetchone()

        assert intervention is not None
        assert intervention["notification_type"] == "permission_prompt"
        assert intervention["resolved_at"] is None

    def test_resolve_intervention(self, db_connection, sample_session):
        """Test resolving an intervention."""
        # Create intervention
        db_connection.execute("""
            INSERT INTO interventions (session_id, notification_type, message)
            VALUES (?, 'permission_prompt', 'Proceed?')
        """, (sample_session,))
        db_connection.commit()

        # Get the ID
        cursor = db_connection.execute("SELECT last_insert_rowid()")
        intervention_id = cursor.fetchone()[0]

        # Resolve it
        db_connection.execute("""
            UPDATE interventions
            SET response = 'Yes, proceed',
                resolved_at = datetime('now')
            WHERE id = ?
        """, (intervention_id,))
        db_connection.commit()

        cursor = db_connection.execute(
            "SELECT response, resolved_at FROM interventions WHERE id = ?",
            (intervention_id,)
        )
        intervention = cursor.fetchone()
        assert intervention["response"] == "Yes, proceed"
        assert intervention["resolved_at"] is not None

    def test_get_unresolved_interventions(self, db_connection, sample_session):
        """Test querying for unresolved interventions."""
        # Create multiple interventions
        db_connection.execute("""
            INSERT INTO interventions (session_id, message) VALUES (?, 'Msg 1')
        """, (sample_session,))
        db_connection.execute("""
            INSERT INTO interventions (session_id, message, resolved_at)
            VALUES (?, 'Msg 2', datetime('now'))
        """, (sample_session,))
        db_connection.execute("""
            INSERT INTO interventions (session_id, message) VALUES (?, 'Msg 3')
        """, (sample_session,))
        db_connection.commit()

        cursor = db_connection.execute("""
            SELECT COUNT(*) as cnt FROM interventions
            WHERE resolved_at IS NULL
        """)
        assert cursor.fetchone()["cnt"] == 2

    def test_intervention_with_item_reference(self, db_connection, sample_session, sample_item):
        """Test creating intervention linked to an item."""
        db_connection.execute("""
            INSERT INTO interventions (session_id, item_id, message)
            VALUES (?, ?, 'Question about this item')
        """, (sample_session, sample_item))
        db_connection.commit()

        cursor = db_connection.execute("""
            SELECT i.message, items.title
            FROM interventions i
            JOIN items ON i.item_id = items.id
            WHERE i.session_id = ?
        """, (sample_session,))
        result = cursor.fetchone()
        assert result["title"] == "Test Item"
