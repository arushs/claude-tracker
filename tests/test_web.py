"""
Tests for watcher_web.py Flask application.
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def web_app(temp_project_dir, db_connection):
    """Create a test Flask application."""
    import watcher_web

    # Patch the paths
    with patch.object(watcher_web, 'PROJECT_DIR', Path(temp_project_dir)):
        with patch.object(watcher_web, 'DB_PATH', Path(temp_project_dir) / '.claude' / 'tracker.db'):
            with patch.object(watcher_web, 'INTERVENTIONS_DIR', Path(temp_project_dir) / '.claude' / 'interventions'):
                with patch.object(watcher_web, 'ITEMS_DIR', Path(temp_project_dir) / '.claude' / 'items'):
                    watcher_web.app.config['TESTING'] = True
                    with watcher_web.app.test_client() as client:
                        yield client


class TestIndexRoute:
    """Test the main index route."""

    def test_index_returns_200(self, web_app):
        """Test that index route returns 200."""
        response = web_app.get('/')
        assert response.status_code == 200

    def test_index_contains_title(self, web_app):
        """Test that index contains the page title."""
        response = web_app.get('/')
        assert b'Claude Orchestrator' in response.data

    def test_index_shows_sessions(self, web_app, db_connection):
        """Test that index shows active sessions."""
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('web-session', 'active', '%1')
        """)
        db_connection.commit()

        response = web_app.get('/')
        assert b'web-session' in response.data

    def test_index_shows_items(self, web_app, db_connection):
        """Test that index shows items."""
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('web-item', 'execute', 'Web Test Task', 'pending')
        """)
        db_connection.commit()

        response = web_app.get('/')
        assert b'Web Test Task' in response.data

    def test_index_shows_interventions(self, web_app, db_connection):
        """Test that index shows pending interventions."""
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('int-session', 'active', '%1')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message, notification_type)
            VALUES ('int-session', 'Please respond', 'permission_prompt')
        """)
        db_connection.commit()

        response = web_app.get('/')
        assert b'Please respond' in response.data
        assert b'Interventions Needed' in response.data


class TestRespondRoute:
    """Test the intervention response route."""

    def test_respond_resolves_intervention(self, web_app, db_connection):
        """Test that responding resolves the intervention."""
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('respond-session', 'active', 'unknown')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message)
            VALUES ('respond-session', 'Need response')
        """)
        db_connection.commit()

        cursor = db_connection.execute("SELECT last_insert_rowid()")
        intervention_id = cursor.fetchone()[0]

        response = web_app.post(
            f'/respond/{intervention_id}',
            data={'response': 'Yes, proceed'},
            follow_redirects=False
        )

        assert response.status_code == 302  # Redirect

        # Verify intervention resolved
        cursor = db_connection.execute(
            "SELECT response, resolved_at FROM interventions WHERE id = ?",
            (intervention_id,)
        )
        intervention = cursor.fetchone()
        assert intervention[0] == 'Yes, proceed'
        assert intervention[1] is not None

    def test_respond_with_empty_response(self, web_app, db_connection):
        """Test that empty response redirects without updating."""
        db_connection.execute("""
            INSERT INTO sessions (id, status, terminal_target)
            VALUES ('empty-session', 'active', 'unknown')
        """)
        db_connection.execute("""
            INSERT INTO interventions (session_id, message)
            VALUES ('empty-session', 'Need response')
        """)
        db_connection.commit()

        cursor = db_connection.execute("SELECT last_insert_rowid()")
        intervention_id = cursor.fetchone()[0]

        response = web_app.post(
            f'/respond/{intervention_id}',
            data={'response': ''},
            follow_redirects=False
        )

        assert response.status_code == 302

        # Verify intervention NOT resolved
        cursor = db_connection.execute(
            "SELECT resolved_at FROM interventions WHERE id = ?",
            (intervention_id,)
        )
        assert cursor.fetchone()[0] is None


class TestAddItemRoute:
    """Test the add item route."""

    def test_add_item_creates_item(self, web_app, db_connection):
        """Test that adding an item creates it in the database."""
        response = web_app.post(
            '/add-item',
            data={
                'type': 'research',
                'title': 'New Research Item',
                'description': 'Description here'
            },
            follow_redirects=False
        )

        assert response.status_code == 302

        cursor = db_connection.execute(
            "SELECT * FROM items WHERE title = 'New Research Item'"
        )
        item = cursor.fetchone()
        assert item is not None

    def test_add_item_with_empty_title(self, web_app, db_connection):
        """Test that empty title redirects without creating."""
        initial_count = db_connection.execute(
            "SELECT COUNT(*) FROM items"
        ).fetchone()[0]

        response = web_app.post(
            '/add-item',
            data={
                'type': 'execute',
                'title': '',
                'description': 'Description'
            },
            follow_redirects=False
        )

        assert response.status_code == 302

        final_count = db_connection.execute(
            "SELECT COUNT(*) FROM items"
        ).fetchone()[0]

        assert final_count == initial_count

    def test_add_item_creates_input_file(self, web_app, db_connection, temp_project_dir):
        """Test that adding an item creates an input file."""
        response = web_app.post(
            '/add-item',
            data={
                'type': 'plan',
                'title': 'Plan with File',
                'description': 'Should create file'
            },
            follow_redirects=False
        )

        cursor = db_connection.execute(
            "SELECT id FROM items WHERE title = 'Plan with File'"
        )
        item_id = cursor.fetchone()[0]

        items_dir = Path(temp_project_dir) / '.claude' / 'items'
        input_file = items_dir / f"{item_id}-input.md"

        assert input_file.exists()
        assert 'Plan with File' in input_file.read_text()


class TestUpdateItemRoute:
    """Test the update item route."""

    def test_update_item_status(self, web_app, db_connection):
        """Test updating an item's status."""
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('update-item', 'execute', 'Task', 'pending')
        """)
        db_connection.commit()

        response = web_app.post(
            '/update-item/update-item',
            data={'status': 'in_progress'},
            follow_redirects=False
        )

        assert response.status_code == 302

        cursor = db_connection.execute(
            "SELECT status FROM items WHERE id = 'update-item'"
        )
        assert cursor.fetchone()[0] == 'in_progress'

    def test_update_item_to_completed(self, web_app, db_connection):
        """Test completing an item sets completed_at."""
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('complete-item', 'execute', 'Task', 'in_progress')
        """)
        db_connection.commit()

        response = web_app.post(
            '/update-item/complete-item',
            data={'status': 'completed'},
            follow_redirects=False
        )

        assert response.status_code == 302

        cursor = db_connection.execute(
            "SELECT status, completed_at FROM items WHERE id = 'complete-item'"
        )
        item = cursor.fetchone()
        assert item[0] == 'completed'
        assert item[1] is not None


class TestApiRoutes:
    """Test the API routes."""

    def test_api_status_returns_json(self, web_app):
        """Test that /api/status returns JSON."""
        response = web_app.get('/api/status')
        assert response.status_code == 200
        assert response.content_type == 'application/json'

    def test_api_status_contains_expected_keys(self, web_app):
        """Test that /api/status contains expected data."""
        response = web_app.get('/api/status')
        data = json.loads(response.data)

        assert 'sessions' in data
        assert 'items' in data
        assert 'interventions' in data
        assert 'timestamp' in data

    def test_api_items_returns_json(self, web_app):
        """Test that /api/items returns JSON."""
        response = web_app.get('/api/items')
        assert response.status_code == 200
        assert response.content_type == 'application/json'

    def test_api_items_filter_by_status(self, web_app, db_connection):
        """Test filtering items by status via API."""
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('api-pending', 'execute', 'Pending', 'pending')
        """)
        db_connection.execute("""
            INSERT INTO items (id, type, title, status)
            VALUES ('api-progress', 'execute', 'In Progress', 'in_progress')
        """)
        db_connection.commit()

        response = web_app.get('/api/items?status=pending')
        data = json.loads(response.data)

        assert len(data) == 1
        assert data[0]['id'] == 'api-pending'
