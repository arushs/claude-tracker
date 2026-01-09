"""
Pytest configuration and fixtures for orchestrator tests.
"""

import os
import sqlite3
import tempfile
import shutil
from pathlib import Path
import pytest


@pytest.fixture
def temp_project_dir():
    """Create a temporary project directory with .claude structure."""
    temp_dir = tempfile.mkdtemp(prefix="claude_test_")
    claude_dir = Path(temp_dir) / ".claude"
    claude_dir.mkdir()
    (claude_dir / "hooks").mkdir()
    (claude_dir / "items").mkdir()
    (claude_dir / "interventions").mkdir()

    # Copy schema
    src_schema = Path(__file__).parent.parent / ".claude" / "schema.sql"
    if src_schema.exists():
        shutil.copy(src_schema, claude_dir / "schema.sql")

    # Copy hook scripts
    src_hooks = Path(__file__).parent.parent / ".claude" / "hooks"
    if src_hooks.exists():
        for hook in src_hooks.glob("*.sh"):
            shutil.copy(hook, claude_dir / "hooks" / hook.name)
            (claude_dir / "hooks" / hook.name).chmod(0o755)

    yield temp_dir

    # Cleanup
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def db_connection(temp_project_dir):
    """Create and initialize a test database."""
    db_path = Path(temp_project_dir) / ".claude" / "tracker.db"
    schema_path = Path(temp_project_dir) / ".claude" / "schema.sql"

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    # Initialize schema
    if schema_path.exists():
        conn.executescript(schema_path.read_text())

    yield conn

    conn.close()


@pytest.fixture
def sample_session(db_connection):
    """Insert a sample session and return its ID."""
    session_id = "test-session-abc123"
    db_connection.execute("""
        INSERT INTO sessions (id, terminal_target, status, cwd)
        VALUES (?, ?, 'active', '/tmp/test')
    """, (session_id, "%1"))
    db_connection.commit()
    return session_id


@pytest.fixture
def sample_item(db_connection):
    """Insert a sample item and return its ID."""
    item_id = "execute-001"
    db_connection.execute("""
        INSERT INTO items (id, type, title, description, status)
        VALUES (?, 'execute', 'Test Item', 'A test item description', 'pending')
    """, (item_id,))
    db_connection.commit()
    return item_id
