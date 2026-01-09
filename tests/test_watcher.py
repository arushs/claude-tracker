"""
Tests for watcher.py functions.
"""

import os
import sys
import sqlite3
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))


class TestWatcherImports:
    """Test that watcher module can be imported."""

    def test_import_watcher(self):
        """Test importing watcher module."""
        # Should not raise
        import watcher
        assert hasattr(watcher, 'get_db')
        assert hasattr(watcher, 'get_pending_interventions')
        assert hasattr(watcher, 'resolve_intervention')


class TestWatcherDatabaseFunctions:
    """Test watcher database functions."""

    def test_get_pending_interventions(self, temp_project_dir, db_connection):
        """Test getting pending interventions."""
        import watcher

        # Create session and interventions
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('watcher-session', 'active', '%1')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message, notification_type)
            VALUES ('watcher-session', 'Test message', 'permission_prompt')
        """)
        db_connection.commit()

        with patch.object(watcher, 'DB_PATH', Path(temp_project_dir) / '.claude' / 'tracker.db'):
            interventions = watcher.get_pending_interventions(db_connection)

        assert len(interventions) == 1
        assert interventions[0]['message'] == 'Test message'
        assert interventions[0]['terminal_target'] == '%1'

    def test_get_pending_interventions_excludes_resolved(self, temp_project_dir, db_connection):
        """Test that resolved interventions are excluded."""
        import watcher

        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('session-2', 'active', '%1')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message, resolved_at)
            VALUES ('session-2', 'Resolved message', datetime('now'))
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message)
            VALUES ('session-2', 'Pending message')
        """)
        db_connection.commit()

        with patch.object(watcher, 'DB_PATH', Path(temp_project_dir) / '.claude' / 'tracker.db'):
            interventions = watcher.get_pending_interventions(db_connection)

        assert len(interventions) == 1
        assert interventions[0]['message'] == 'Pending message'

    def test_get_sessions(self, temp_project_dir, db_connection):
        """Test getting active sessions."""
        import watcher

        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('active-1', 'active', '%1')
        """)
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('active-2', 'active', '%2')
        """)
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('dead-1', 'dead', '%3')
        """)
        db_connection.commit()

        with patch.object(watcher, 'DB_PATH', Path(temp_project_dir) / '.claude' / 'tracker.db'):
            sessions = watcher.get_sessions(db_connection)

        assert len(sessions) == 2
        session_ids = [s['id'] for s in sessions]
        assert 'active-1' in session_ids
        assert 'active-2' in session_ids
        assert 'dead-1' not in session_ids

    def test_get_items_by_status(self, temp_project_dir, db_connection):
        """Test getting items filtered by status."""
        import watcher

        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('pending-1', 'execute', 'Pending Task', 'pending')
        """)
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('progress-1', 'execute', 'In Progress', 'in_progress')
        """)
        db_connection.commit()

        with patch.object(watcher, 'DB_PATH', Path(temp_project_dir) / '.claude' / 'tracker.db'):
            pending = watcher.get_items_by_status(db_connection, 'pending')
            in_progress = watcher.get_items_by_status(db_connection, 'in_progress')

        assert len(pending) == 1
        assert pending[0]['id'] == 'pending-1'
        assert len(in_progress) == 1
        assert in_progress[0]['id'] == 'progress-1'


class TestResolveIntervention:
    """Test intervention resolution."""

    def test_resolve_intervention_updates_db(self, temp_project_dir, db_connection):
        """Test that resolving intervention updates the database."""
        import watcher

        # Create intervention
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('resolve-session', 'active', 'unknown')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message)
            VALUES ('resolve-session', 'Need response')
        """)
        db_connection.commit()

        cursor = db_connection.execute("SELECT last_insert_rowid()")
        intervention_id = cursor.fetchone()[0]

        interventions_dir = Path(temp_project_dir) / '.claude' / 'interventions'

        with patch.object(watcher, 'INTERVENTIONS_DIR', interventions_dir):
            result = watcher.resolve_intervention(
                db_connection,
                intervention_id,
                "Yes, proceed",
                None
            )

        # Verify database updated
        cursor = db_connection.execute(
            "SELECT response, resolved_at FROM interventions WHERE id = ?",
            (intervention_id,)
        )
        intervention = cursor.fetchone()
        assert intervention['response'] == "Yes, proceed"
        assert intervention['resolved_at'] is not None

    def test_resolve_intervention_writes_file(self, temp_project_dir, db_connection):
        """Test that resolving intervention writes response file."""
        import watcher

        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('file-session', 'active', 'unknown')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message)
            VALUES ('file-session', 'Need response')
        """)
        db_connection.commit()

        cursor = db_connection.execute("SELECT last_insert_rowid()")
        intervention_id = cursor.fetchone()[0]

        interventions_dir = Path(temp_project_dir) / '.claude' / 'interventions'

        with patch.object(watcher, 'INTERVENTIONS_DIR', interventions_dir):
            watcher.resolve_intervention(
                db_connection,
                intervention_id,
                "Response content",
                None
            )

        # Verify file written
        response_file = interventions_dir / f"{intervention_id}-response.md"
        assert response_file.exists()
        assert response_file.read_text() == "Response content"

    @patch('subprocess.run')
    def test_resolve_intervention_sends_tmux_keys(self, mock_run, temp_project_dir, db_connection):
        """Test that resolving intervention sends tmux keys."""
        import watcher

        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('tmux-session', 'active', '%5')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message)
            VALUES ('tmux-session', 'Need response')
        """)
        db_connection.commit()

        cursor = db_connection.execute("SELECT last_insert_rowid()")
        intervention_id = cursor.fetchone()[0]

        interventions_dir = Path(temp_project_dir) / '.claude' / 'interventions'
        mock_run.return_value = MagicMock(returncode=0)

        with patch.object(watcher, 'INTERVENTIONS_DIR', interventions_dir):
            result = watcher.resolve_intervention(
                db_connection,
                intervention_id,
                "Response",
                "%5"
            )

        assert result is True
        mock_run.assert_called_once()
        call_args = mock_run.call_args[0][0]
        assert 'tmux' in call_args
        assert 'send-keys' in call_args
        assert '-t' in call_args
        assert '%5' in call_args

    def test_resolve_intervention_handles_unknown_terminal(self, temp_project_dir, db_connection):
        """Test that unknown terminal is handled gracefully."""
        import watcher

        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('unknown-session', 'active', 'unknown-abc')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message)
            VALUES ('unknown-session', 'Need response')
        """)
        db_connection.commit()

        cursor = db_connection.execute("SELECT last_insert_rowid()")
        intervention_id = cursor.fetchone()[0]

        interventions_dir = Path(temp_project_dir) / '.claude' / 'interventions'

        with patch.object(watcher, 'INTERVENTIONS_DIR', interventions_dir):
            result = watcher.resolve_intervention(
                db_connection,
                intervention_id,
                "Response",
                "unknown-abc"
            )

        # Should return False but not error
        assert result is False

        # File should still be written
        response_file = interventions_dir / f"{intervention_id}-response.md"
        assert response_file.exists()


class TestColors:
    """Test the Colors class."""

    def test_colors_defined(self):
        """Test that color codes are defined."""
        import watcher

        assert hasattr(watcher.Colors, 'RESET')
        assert hasattr(watcher.Colors, 'RED')
        assert hasattr(watcher.Colors, 'GREEN')
        assert hasattr(watcher.Colors, 'YELLOW')
        assert hasattr(watcher.Colors, 'BLUE')

    def test_color_codes_are_ansi(self):
        """Test that color codes are valid ANSI escape sequences."""
        import watcher

        assert watcher.Colors.RESET.startswith('\033[')
        assert watcher.Colors.RED.startswith('\033[')
