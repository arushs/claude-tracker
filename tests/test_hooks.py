"""
Tests for hook scripts.
"""

import json
import os
import sqlite3
import subprocess
from pathlib import Path
import pytest


class TestSessionStartHook:
    """Tests for session-start.sh hook."""

    def test_registers_new_session(self, temp_project_dir, db_connection):
        """Test that session-start hook registers a new session."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "session-start.sh"

        input_data = json.dumps({
            "session_id": "new-session-001",
            "cwd": "/home/test/project",
            "source": "startup"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0
        assert "Session Registered" in result.stdout

        # Verify session in database
        cursor = db_connection.execute(
            "SELECT * FROM sessions WHERE id = 'new-session-001'"
        )
        session = cursor.fetchone()
        assert session is not None
        assert session["status"] == "active"
        assert session["cwd"] == "/home/test/project"

    def test_updates_existing_session(self, temp_project_dir, db_connection):
        """Test that session-start hook updates an existing session."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "session-start.sh"

        # Create existing session
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('existing-session', 'dead', 'old-terminal')
        """)
        db_connection.commit()

        input_data = json.dumps({
            "session_id": "existing-session",
            "cwd": "/new/path",
            "source": "resume"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0

        # Verify session was updated
        cursor = db_connection.execute(
            "SELECT status, cwd FROM sessions WHERE id = 'existing-session'"
        )
        session = cursor.fetchone()
        assert session["status"] == "active"
        assert session["cwd"] == "/new/path"

    def test_shows_pending_items(self, temp_project_dir, db_connection):
        """Test that session-start shows pending items."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "session-start.sh"

        # Create pending items
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('research-001', 'research', 'Investigate Bug', 'pending')
        """)
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('execute-001', 'execute', 'Fix Bug', 'pending')
        """)
        db_connection.commit()

        input_data = json.dumps({
            "session_id": "session-with-items",
            "cwd": "/test",
            "source": "startup"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0
        assert "Pending Items" in result.stdout
        assert "research-001" in result.stdout
        assert "execute-001" in result.stdout

    def test_handles_missing_session_id(self, temp_project_dir):
        """Test that hook handles missing session_id gracefully."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "session-start.sh"

        input_data = json.dumps({
            "cwd": "/test",
            "source": "startup"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode != 0
        assert "session_id" in result.stderr.lower()


class TestSessionEndHook:
    """Tests for session-end.sh hook."""

    def test_marks_session_dead(self, temp_project_dir, db_connection):
        """Test that session-end marks session as dead."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "session-end.sh"

        # Create active session
        db_connection.execute("""
            INSERT INTO sessions (id, status)
            VALUES ('ending-session', 'active')
        """)
        db_connection.commit()

        input_data = json.dumps({
            "session_id": "ending-session",
            "reason": "user_exit"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0

        # Verify session is dead
        cursor = db_connection.execute(
            "SELECT status FROM sessions WHERE id = 'ending-session'"
        )
        assert cursor.fetchone()["status"] == "dead"

    def test_unclaims_items(self, temp_project_dir, db_connection):
        """Test that session-end unclaims items."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "session-end.sh"

        # Create session with claimed items
        db_connection.execute("""
            INSERT INTO sessions (id, status)
            VALUES ('session-with-items', 'active')
        """)
        db_connection.execute("""
            INSERT INTO items (id, type, title, status, claimed_by)
            VALUES ('claimed-item', 'execute', 'Claimed Task', 'in_progress', 'session-with-items')
        """)
        db_connection.commit()

        input_data = json.dumps({
            "session_id": "session-with-items",
            "reason": "crash"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0

        # Verify item is unclaimed
        cursor = db_connection.execute(
            "SELECT status, claimed_by FROM items WHERE id = 'claimed-item'"
        )
        item = cursor.fetchone()
        assert item["status"] == "pending"
        assert item["claimed_by"] is None


class TestNotificationHook:
    """Tests for notification.sh hook."""

    def test_creates_intervention(self, temp_project_dir, db_connection):
        """Test that notification hook creates an intervention."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "notification.sh"

        # Create session first
        db_connection.execute("""
            INSERT INTO sessions (id, status)
            VALUES ('notifying-session', 'active')
        """)
        db_connection.commit()

        input_data = json.dumps({
            "session_id": "notifying-session",
            "message": "Do you want to delete this file?",
            "notification_type": "permission_prompt"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0
        assert "Intervention Created" in result.stdout

        # Verify intervention in database
        cursor = db_connection.execute("""
            SELECT * FROM interventions WHERE session_id = 'notifying-session'
        """)
        intervention = cursor.fetchone()
        assert intervention is not None
        assert intervention["message"] == "Do you want to delete this file?"
        assert intervention["notification_type"] == "permission_prompt"
        assert intervention["resolved_at"] is None

    def test_links_intervention_to_current_item(self, temp_project_dir, db_connection):
        """Test that intervention is linked to session's current item."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "notification.sh"

        # Create session with current item
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('current-item', 'execute', 'Current Task', 'in_progress')
        """)
        db_connection.execute("""
            INSERT INTO sessions (id, status, current_item_id)
            VALUES ('session-with-item', 'active', 'current-item')
        """)
        db_connection.commit()

        input_data = json.dumps({
            "session_id": "session-with-item",
            "message": "Question about this task",
            "notification_type": "idle_prompt"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0

        # Verify intervention is linked to item
        cursor = db_connection.execute("""
            SELECT item_id FROM interventions WHERE session_id = 'session-with-item'
        """)
        assert cursor.fetchone()["item_id"] == "current-item"

    def test_handles_special_characters_in_message(self, temp_project_dir, db_connection):
        """Test that hook handles special characters in message."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "notification.sh"

        db_connection.execute("""
            INSERT INTO sessions (id, status)
            VALUES ('special-session', 'active')
        """)
        db_connection.commit()

        # Message with special SQL characters
        input_data = json.dumps({
            "session_id": "special-session",
            "message": "It's a test with 'quotes' and \"double quotes\"",
            "notification_type": "permission_prompt"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0

        cursor = db_connection.execute("""
            SELECT message FROM interventions WHERE session_id = 'special-session'
        """)
        msg = cursor.fetchone()["message"]
        assert "quotes" in msg


class TestStopHook:
    """Tests for stop.sh hook."""

    def test_marks_items_completed(self, temp_project_dir, db_connection):
        """Test that stop hook marks items as completed."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "stop.sh"

        # Create items to complete
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('item-to-complete', 'execute', 'Task', 'in_progress')
        """)
        db_connection.commit()

        input_data = json.dumps({
            "session_id": "stop-session",
            "decision": "approve",
            "completed_items": ["item-to-complete"],
            "new_items": [],
            "summary": "Completed the task"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0

        cursor = db_connection.execute(
            "SELECT status, completed_at FROM items WHERE id = 'item-to-complete'"
        )
        item = cursor.fetchone()
        assert item["status"] == "completed"
        assert item["completed_at"] is not None

    def test_creates_new_items(self, temp_project_dir, db_connection):
        """Test that stop hook creates new items from analysis."""
        hook_path = Path(temp_project_dir) / ".claude" / "hooks" / "stop.sh"

        input_data = json.dumps({
            "session_id": "stop-session",
            "decision": "approve",
            "completed_items": [],
            "new_items": [
                {
                    "type": "research",
                    "title": "New Research Task",
                    "description": "Investigate something"
                },
                {
                    "type": "execute",
                    "title": "New Execute Task",
                    "description": "Implement something"
                }
            ],
            "summary": "Found new work"
        })

        result = subprocess.run(
            [str(hook_path)],
            input=input_data,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        assert result.returncode == 0

        # Verify new items were created
        cursor = db_connection.execute(
            "SELECT COUNT(*) as cnt FROM items WHERE status = 'pending'"
        )
        assert cursor.fetchone()["cnt"] >= 2

        # Check specific item
        cursor = db_connection.execute(
            "SELECT * FROM items WHERE title = 'New Research Task'"
        )
        item = cursor.fetchone()
        assert item is not None
        assert item["type"] == "research"
        assert item["status"] == "pending"
