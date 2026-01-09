"""
Integration tests for the orchestrator system.
"""

import json
import os
import subprocess
from pathlib import Path
import pytest


class TestFullWorkflow:
    """Test complete workflows through the system."""

    def test_session_lifecycle(self, temp_project_dir, db_connection):
        """Test complete session lifecycle: start -> work -> end."""
        hooks_dir = Path(temp_project_dir) / ".claude" / "hooks"

        # 1. Start session
        start_input = json.dumps({
            "session_id": "lifecycle-session",
            "cwd": "/test/project",
            "source": "startup"
        })

        result = subprocess.run(
            [str(hooks_dir / "session-start.sh")],
            input=start_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )
        assert result.returncode == 0

        # Verify session is active
        cursor = db_connection.execute(
            "SELECT status FROM sessions WHERE id = 'lifecycle-session'"
        )
        assert cursor.fetchone()["status"] == "active"

        # 2. Simulate notification/intervention
        notif_input = json.dumps({
            "session_id": "lifecycle-session",
            "message": "Proceed with operation?",
            "notification_type": "permission_prompt"
        })

        result = subprocess.run(
            [str(hooks_dir / "notification.sh")],
            input=notif_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )
        assert result.returncode == 0

        # Verify intervention created
        cursor = db_connection.execute(
            "SELECT COUNT(*) as cnt FROM interventions WHERE session_id = 'lifecycle-session'"
        )
        assert cursor.fetchone()["cnt"] == 1

        # 3. End session
        end_input = json.dumps({
            "session_id": "lifecycle-session",
            "reason": "completed"
        })

        result = subprocess.run(
            [str(hooks_dir / "session-end.sh")],
            input=end_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )
        assert result.returncode == 0

        # Verify session is dead
        cursor = db_connection.execute(
            "SELECT status FROM sessions WHERE id = 'lifecycle-session'"
        )
        assert cursor.fetchone()["status"] == "dead"

    def test_item_workflow(self, temp_project_dir, db_connection):
        """Test item workflow: create -> claim -> complete."""
        hooks_dir = Path(temp_project_dir) / ".claude" / "hooks"

        # 1. Create initial items via stop hook (simulating session analysis)
        stop_input = json.dumps({
            "session_id": "item-workflow-session",
            "decision": "approve",
            "completed_items": [],
            "new_items": [
                {"type": "research", "title": "Research Task", "description": "Do research"},
                {"type": "execute", "title": "Execute Task", "description": "Do work"}
            ],
            "summary": "Created items"
        })

        result = subprocess.run(
            [str(hooks_dir / "stop.sh")],
            input=stop_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )
        assert result.returncode == 0

        # Verify items created
        cursor = db_connection.execute(
            "SELECT COUNT(*) as cnt FROM items WHERE status = 'pending'"
        )
        assert cursor.fetchone()["cnt"] >= 2

        # 2. Get item ID
        cursor = db_connection.execute(
            "SELECT id FROM items WHERE title = 'Research Task'"
        )
        item_id = cursor.fetchone()["id"]

        # 3. Simulate claiming (manual DB update as would happen via session)
        db_connection.execute("""
            UPDATE items SET status = 'in_progress' WHERE id = ?
        """, (item_id,))
        db_connection.commit()

        # 4. Complete via stop hook
        stop_input = json.dumps({
            "session_id": "item-workflow-session-2",
            "decision": "approve",
            "completed_items": [item_id],
            "new_items": [],
            "summary": "Completed research"
        })

        result = subprocess.run(
            [str(hooks_dir / "stop.sh")],
            input=stop_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )
        assert result.returncode == 0

        # Verify item completed
        cursor = db_connection.execute(
            "SELECT status FROM items WHERE id = ?", (item_id,)
        )
        assert cursor.fetchone()["status"] == "completed"

    def test_multiple_sessions_concurrent(self, temp_project_dir, db_connection):
        """Test multiple sessions can work concurrently."""
        hooks_dir = Path(temp_project_dir) / ".claude" / "hooks"

        # Start multiple sessions
        for i in range(3):
            start_input = json.dumps({
                "session_id": f"concurrent-session-{i}",
                "cwd": f"/project/{i}",
                "source": "startup"
            })

            result = subprocess.run(
                [str(hooks_dir / "session-start.sh")],
                input=start_input,
                capture_output=True,
                text=True,
                env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
            )
            assert result.returncode == 0

        # Verify all sessions active
        cursor = db_connection.execute(
            "SELECT COUNT(*) as cnt FROM sessions WHERE status = 'active'"
        )
        assert cursor.fetchone()["cnt"] == 3

        # Create items and have different sessions work on them
        for i in range(3):
            db_connection.execute("""
                INSERT INTO items (id, type, title, status, claimed_by)
                VALUES (?, 'execute', ?, 'in_progress', ?)
            """, (f"concurrent-item-{i}", f"Task {i}", f"concurrent-session-{i}"))
        db_connection.commit()

        # End one session - its items should be unclaimed
        end_input = json.dumps({
            "session_id": "concurrent-session-1",
            "reason": "crash"
        })

        result = subprocess.run(
            [str(hooks_dir / "session-end.sh")],
            input=end_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )
        assert result.returncode == 0

        # Verify item from crashed session is pending
        cursor = db_connection.execute(
            "SELECT status, claimed_by FROM items WHERE id = 'concurrent-item-1'"
        )
        item = cursor.fetchone()
        assert item["status"] == "pending"
        assert item["claimed_by"] is None

        # Other items should still be in progress
        cursor = db_connection.execute(
            "SELECT status FROM items WHERE id = 'concurrent-item-0'"
        )
        assert cursor.fetchone()["status"] == "in_progress"

    def test_intervention_response_flow(self, temp_project_dir, db_connection):
        """Test full intervention flow: create -> watcher resolve."""
        import sys
        sys.path.insert(0, str(Path(temp_project_dir).parent.parent))

        hooks_dir = Path(temp_project_dir) / ".claude" / "hooks"
        interventions_dir = Path(temp_project_dir) / ".claude" / "interventions"

        # 1. Start session
        start_input = json.dumps({
            "session_id": "intervention-session",
            "cwd": "/test",
            "source": "startup"
        })

        subprocess.run(
            [str(hooks_dir / "session-start.sh")],
            input=start_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        # 2. Create intervention
        notif_input = json.dumps({
            "session_id": "intervention-session",
            "message": "Delete file.txt?",
            "notification_type": "permission_prompt"
        })

        subprocess.run(
            [str(hooks_dir / "notification.sh")],
            input=notif_input,
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir}
        )

        # Get intervention ID
        cursor = db_connection.execute(
            "SELECT id FROM interventions WHERE session_id = 'intervention-session'"
        )
        intervention_id = cursor.fetchone()["id"]

        # 3. Resolve via watcher function
        import watcher
        from unittest.mock import patch

        with patch.object(watcher, 'INTERVENTIONS_DIR', interventions_dir):
            watcher.resolve_intervention(
                db_connection,
                intervention_id,
                "Yes, delete it",
                "unknown"
            )

        # 4. Verify intervention resolved
        cursor = db_connection.execute(
            "SELECT response, resolved_at FROM interventions WHERE id = ?",
            (intervention_id,)
        )
        intervention = cursor.fetchone()
        assert intervention["response"] == "Yes, delete it"
        assert intervention["resolved_at"] is not None

        # 5. Verify response file exists
        response_file = interventions_dir / f"{intervention_id}-response.md"
        assert response_file.exists()
        assert response_file.read_text() == "Yes, delete it"


class TestSetupScript:
    """Test the setup.sh script."""

    def test_setup_creates_directories(self, temp_project_dir):
        """Test that setup creates required directories."""
        # Remove existing structure
        import shutil
        claude_dir = Path(temp_project_dir) / ".claude"
        shutil.rmtree(claude_dir)

        # Create minimal structure for setup
        claude_dir.mkdir()

        # Copy schema
        src_schema = Path(__file__).parent.parent / ".claude" / "schema.sql"
        if src_schema.exists():
            shutil.copy(src_schema, claude_dir / "schema.sql")

        setup_script = Path(__file__).parent.parent / "setup.sh"

        result = subprocess.run(
            [str(setup_script)],
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir},
            cwd=temp_project_dir
        )

        # Check directories created
        assert (claude_dir / "hooks").exists()
        assert (claude_dir / "items").exists()
        assert (claude_dir / "interventions").exists()

    def test_setup_initializes_database(self, temp_project_dir):
        """Test that setup initializes the database."""
        import shutil

        claude_dir = Path(temp_project_dir) / ".claude"
        db_path = claude_dir / "tracker.db"

        # Remove existing database
        if db_path.exists():
            db_path.unlink()

        setup_script = Path(__file__).parent.parent / "setup.sh"

        result = subprocess.run(
            [str(setup_script)],
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": temp_project_dir},
            cwd=temp_project_dir
        )

        assert result.returncode == 0
        assert db_path.exists()

        # Verify tables exist
        import sqlite3
        conn = sqlite3.connect(db_path)
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        tables = {row[0] for row in cursor.fetchall()}
        conn.close()

        assert "sessions" in tables
        assert "items" in tables
        assert "interventions" in tables
