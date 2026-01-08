#!/usr/bin/env python3
"""
Claude Code Orchestrator - Web UI

A Flask-based web interface for:
- Viewing sessions, items, and interventions
- Responding to interventions
- Managing the work queue
- Real-time status updates

Run with: python3 watcher_web.py
Access at: http://localhost:5000
"""

import sqlite3
import subprocess
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional

try:
    from flask import Flask, render_template_string, request, redirect, jsonify, url_for
except ImportError:
    print("Flask is required. Install with: pip install flask")
    sys.exit(1)

app = Flask(__name__)

# Configuration
PROJECT_DIR = Path(os.environ.get('CLAUDE_PROJECT_DIR', os.getcwd()))
DB_PATH = PROJECT_DIR / '.claude' / 'tracker.db'
INTERVENTIONS_DIR = PROJECT_DIR / '.claude' / 'interventions'
ITEMS_DIR = PROJECT_DIR / '.claude' / 'items'

# HTML Template
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Claude Orchestrator</title>
    <style>
        :root {
            --bg-primary: #1a1a2e;
            --bg-secondary: #16213e;
            --bg-card: #0f3460;
            --text-primary: #eee;
            --text-secondary: #aaa;
            --accent-blue: #4a90d9;
            --accent-green: #4caf50;
            --accent-yellow: #ffc107;
            --accent-red: #f44336;
            --accent-purple: #9c27b0;
            --accent-cyan: #00bcd4;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            min-height: 100vh;
            padding: 20px;
        }

        .container {
            max-width: 1400px;
            margin: 0 auto;
        }

        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 30px;
            padding-bottom: 20px;
            border-bottom: 1px solid var(--bg-card);
        }

        h1 {
            font-size: 1.8rem;
            display: flex;
            align-items: center;
            gap: 10px;
        }

        h1 span {
            font-size: 2rem;
        }

        .meta {
            color: var(--text-secondary);
            font-size: 0.85rem;
        }

        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
            gap: 20px;
        }

        .section {
            background: var(--bg-secondary);
            border-radius: 12px;
            padding: 20px;
            border: 1px solid var(--bg-card);
        }

        .section h2 {
            font-size: 1.1rem;
            margin-bottom: 15px;
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .section h2 .count {
            background: var(--bg-card);
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 0.8rem;
        }

        .intervention-alert {
            background: linear-gradient(135deg, #ffc107 0%, #ff9800 100%);
            color: #000;
            animation: pulse 2s infinite;
        }

        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.85; }
        }

        .intervention-alert h2 {
            color: #000;
        }

        .card {
            background: var(--bg-card);
            border-radius: 8px;
            padding: 15px;
            margin-bottom: 10px;
        }

        .card:last-child {
            margin-bottom: 0;
        }

        .card-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 10px;
        }

        .card-title {
            font-weight: 600;
            font-size: 0.95rem;
        }

        .badge {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 12px;
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
        }

        .badge-research { background: var(--accent-purple); color: white; }
        .badge-plan { background: var(--accent-yellow); color: black; }
        .badge-execute { background: var(--accent-green); color: white; }

        .badge-pending { background: #6c757d; }
        .badge-in_progress { background: var(--accent-blue); }
        .badge-claimed { background: var(--accent-cyan); color: black; }
        .badge-blocked { background: var(--accent-red); }
        .badge-completed { background: var(--accent-green); }
        .badge-failed { background: var(--accent-red); }

        .badge-active { background: var(--accent-green); }
        .badge-dead { background: #6c757d; }

        .card-meta {
            font-size: 0.8rem;
            color: var(--text-secondary);
            margin-top: 8px;
        }

        .card-meta span {
            margin-right: 15px;
        }

        .message-box {
            background: rgba(0,0,0,0.3);
            border-radius: 6px;
            padding: 12px;
            font-family: monospace;
            font-size: 0.85rem;
            white-space: pre-wrap;
            word-break: break-word;
            max-height: 200px;
            overflow-y: auto;
            margin: 10px 0;
        }

        form {
            margin-top: 15px;
        }

        textarea {
            width: 100%;
            min-height: 80px;
            padding: 12px;
            border: none;
            border-radius: 8px;
            background: rgba(0,0,0,0.3);
            color: var(--text-primary);
            font-family: inherit;
            font-size: 0.9rem;
            resize: vertical;
            margin-bottom: 10px;
        }

        textarea:focus {
            outline: 2px solid var(--accent-blue);
        }

        button, .btn {
            padding: 10px 20px;
            border: none;
            border-radius: 6px;
            font-size: 0.9rem;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.1s, opacity 0.1s;
        }

        button:hover, .btn:hover {
            transform: translateY(-1px);
            opacity: 0.9;
        }

        button:active, .btn:active {
            transform: translateY(0);
        }

        .btn-primary {
            background: var(--accent-blue);
            color: white;
        }

        .btn-success {
            background: var(--accent-green);
            color: white;
        }

        .btn-secondary {
            background: #6c757d;
            color: white;
            text-decoration: none;
            display: inline-block;
        }

        .empty-state {
            text-align: center;
            padding: 30px;
            color: var(--text-secondary);
        }

        .status-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            margin-right: 6px;
        }

        .status-dot.active { background: var(--accent-green); }
        .status-dot.dead { background: #6c757d; }

        .refresh-notice {
            text-align: center;
            padding: 10px;
            color: var(--text-secondary);
            font-size: 0.8rem;
        }

        .actions {
            display: flex;
            gap: 10px;
            margin-top: 15px;
        }

        select {
            padding: 10px 15px;
            border: none;
            border-radius: 6px;
            background: rgba(0,0,0,0.3);
            color: var(--text-primary);
            font-size: 0.9rem;
        }

        input[type="text"] {
            padding: 10px 15px;
            border: none;
            border-radius: 6px;
            background: rgba(0,0,0,0.3);
            color: var(--text-primary);
            font-size: 0.9rem;
            width: 100%;
            margin-bottom: 10px;
        }

        input[type="text"]:focus {
            outline: 2px solid var(--accent-blue);
        }

        .add-form {
            background: var(--bg-card);
            border-radius: 8px;
            padding: 15px;
        }

        .form-row {
            display: flex;
            gap: 10px;
            margin-bottom: 10px;
        }

        .form-row select {
            width: 150px;
        }

        .form-row input {
            flex: 1;
            margin-bottom: 0;
        }
    </style>
    <meta http-equiv="refresh" content="5">
</head>
<body>
    <div class="container">
        <header>
            <h1><span>🎭</span> Claude Orchestrator</h1>
            <div class="meta">
                Last updated: {{ now }}<br>
                Auto-refresh: 5s
            </div>
        </header>

        {% if interventions %}
        <div class="section intervention-alert" style="margin-bottom: 20px;">
            <h2>⚠️ Interventions Needed</h2>
            {% for inv in interventions %}
            <div class="card" style="background: rgba(0,0,0,0.2);">
                <div class="card-header">
                    <div class="card-title">Intervention #{{ inv.id }}</div>
                    <span class="badge badge-{{ inv.notification_type or 'unknown' }}">{{ inv.notification_type or 'unknown' }}</span>
                </div>
                <div class="card-meta">
                    <span>Session: {{ inv.session_id[:16] }}...</span>
                    <span>Terminal: {{ inv.terminal_target }}</span>
                    {% if inv.item_id %}<span>Item: {{ inv.item_id }}</span>{% endif %}
                </div>
                <div class="message-box">{{ inv.message }}</div>
                <form method="POST" action="/respond/{{ inv.id }}">
                    <textarea name="response" placeholder="Type your response..." required></textarea>
                    <button type="submit" class="btn-success">Send Response</button>
                </form>
            </div>
            {% endfor %}
        </div>
        {% endif %}

        <div class="grid">
            <div class="section">
                <h2>📡 Sessions <span class="count">{{ sessions|length }}</span></h2>
                {% if sessions %}
                    {% for s in sessions %}
                    <div class="card">
                        <div class="card-header">
                            <div class="card-title">
                                <span class="status-dot {{ s.status }}"></span>
                                {{ s.id[:20] }}...
                            </div>
                            <span class="badge badge-{{ s.status }}">{{ s.status }}</span>
                        </div>
                        <div class="card-meta">
                            <span>Terminal: {{ s.terminal_target or 'unknown' }}</span><br>
                            <span>Working on: {{ s.current_item_id or 'none' }}</span><br>
                            <span>Last seen: {{ s.last_seen_at }}</span>
                        </div>
                    </div>
                    {% endfor %}
                {% else %}
                    <div class="empty-state">No active sessions</div>
                {% endif %}
            </div>

            <div class="section">
                <h2>➕ Add Item</h2>
                <div class="add-form">
                    <form method="POST" action="/add-item">
                        <div class="form-row">
                            <select name="type" required>
                                <option value="research">Research</option>
                                <option value="plan">Plan</option>
                                <option value="execute">Execute</option>
                            </select>
                            <input type="text" name="title" placeholder="Item title..." required>
                        </div>
                        <textarea name="description" placeholder="Description (optional)..." style="min-height: 60px;"></textarea>
                        <button type="submit" class="btn-primary">Add Item</button>
                    </form>
                </div>
            </div>
        </div>

        <div style="margin-top: 20px;">
            <div class="section">
                <h2>📋 Items</h2>
                {% set status_order = ['in_progress', 'pending', 'claimed', 'blocked', 'completed', 'failed'] %}
                {% for status in status_order %}
                    {% set status_items = items|selectattr('status', 'equalto', status)|list %}
                    {% if status_items %}
                    <h3 style="margin: 20px 0 10px 0; color: var(--text-secondary); font-size: 0.9rem;">
                        {{ status|upper }} ({{ status_items|length }})
                    </h3>
                    {% for item in status_items %}
                    <div class="card">
                        <div class="card-header">
                            <div class="card-title">
                                <span class="badge badge-{{ item.type }}">{{ item.type }}</span>
                                {{ item.id }}
                            </div>
                            <span class="badge badge-{{ item.status }}">{{ item.status }}</span>
                        </div>
                        <div>{{ item.title }}</div>
                        {% if item.description %}
                        <div class="card-meta">{{ item.description[:100] }}{% if item.description|length > 100 %}...{% endif %}</div>
                        {% endif %}
                        {% if item.claimed_by %}
                        <div class="card-meta">Claimed by: {{ item.claimed_by[:16] }}...</div>
                        {% endif %}
                        {% if status not in ['completed', 'failed'] %}
                        <div class="actions">
                            {% if status == 'pending' %}
                            <form method="POST" action="/update-item/{{ item.id }}" style="margin: 0;">
                                <input type="hidden" name="status" value="in_progress">
                                <button type="submit" class="btn-primary" style="padding: 5px 10px; font-size: 0.8rem;">Start</button>
                            </form>
                            {% endif %}
                            {% if status in ['in_progress', 'claimed'] %}
                            <form method="POST" action="/update-item/{{ item.id }}" style="margin: 0;">
                                <input type="hidden" name="status" value="completed">
                                <button type="submit" class="btn-success" style="padding: 5px 10px; font-size: 0.8rem;">Complete</button>
                            </form>
                            <form method="POST" action="/update-item/{{ item.id }}" style="margin: 0;">
                                <input type="hidden" name="status" value="blocked">
                                <button type="submit" class="btn-secondary" style="padding: 5px 10px; font-size: 0.8rem;">Block</button>
                            </form>
                            {% endif %}
                            {% if status == 'blocked' %}
                            <form method="POST" action="/update-item/{{ item.id }}" style="margin: 0;">
                                <input type="hidden" name="status" value="pending">
                                <button type="submit" class="btn-primary" style="padding: 5px 10px; font-size: 0.8rem;">Unblock</button>
                            </form>
                            {% endif %}
                        </div>
                        {% endif %}
                    </div>
                    {% endfor %}
                    {% endif %}
                {% endfor %}

                {% if not items %}
                <div class="empty-state">No items in the queue</div>
                {% endif %}
            </div>
        </div>

        <div class="refresh-notice">
            Page auto-refreshes every 5 seconds
        </div>
    </div>
</body>
</html>
"""


def get_db() -> sqlite3.Connection:
    """Get a database connection."""
    if not DB_PATH.exists():
        return None
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@app.route('/')
def index():
    """Main dashboard."""
    db = get_db()
    if not db:
        return "Database not found. Run ./setup.sh first.", 500

    sessions = db.execute("""
        SELECT * FROM sessions
        ORDER BY status ASC, last_seen_at DESC
    """).fetchall()

    items = db.execute("""
        SELECT * FROM items
        ORDER BY
            CASE status
                WHEN 'in_progress' THEN 1
                WHEN 'pending' THEN 2
                WHEN 'claimed' THEN 3
                WHEN 'blocked' THEN 4
                WHEN 'completed' THEN 5
                WHEN 'failed' THEN 6
            END,
            updated_at DESC
    """).fetchall()

    interventions = db.execute("""
        SELECT i.*, s.terminal_target
        FROM interventions i
        JOIN sessions s ON i.session_id = s.id
        WHERE i.resolved_at IS NULL
        ORDER BY i.created_at ASC
    """).fetchall()

    db.close()

    return render_template_string(
        HTML_TEMPLATE,
        sessions=sessions,
        items=items,
        interventions=interventions,
        now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    )


@app.route('/respond/<int:inv_id>', methods=['POST'])
def respond(inv_id: int):
    """Respond to an intervention."""
    response = request.form.get('response', '').strip()
    if not response:
        return redirect('/')

    db = get_db()
    if not db:
        return "Database not found", 500

    # Get intervention details
    inv = db.execute("""
        SELECT i.*, s.terminal_target
        FROM interventions i
        JOIN sessions s ON i.session_id = s.id
        WHERE i.id = ?
    """, (inv_id,)).fetchone()

    if inv:
        # Ensure directory exists
        INTERVENTIONS_DIR.mkdir(parents=True, exist_ok=True)

        # Write response file
        response_path = INTERVENTIONS_DIR / f"{inv_id}-response.md"
        response_path.write_text(response)

        # Update database
        db.execute("""
            UPDATE interventions
            SET response = ?,
                response_path = ?,
                resolved_at = datetime('now')
            WHERE id = ?
        """, (response, str(response_path), inv_id))
        db.commit()

        # Send tmux keys if possible
        terminal = inv['terminal_target']
        if terminal and terminal != 'unknown' and not terminal.startswith('unknown-'):
            try:
                subprocess.run(
                    ['tmux', 'send-keys', '-t', terminal,
                     f"Response ready at {response_path}. Please continue.", 'Enter'],
                    check=True,
                    capture_output=True
                )
            except:
                pass

    db.close()
    return redirect('/')


@app.route('/add-item', methods=['POST'])
def add_item():
    """Add a new item."""
    item_type = request.form.get('type', 'execute')
    title = request.form.get('title', '').strip()
    description = request.form.get('description', '').strip()

    if not title:
        return redirect('/')

    if item_type not in ('research', 'plan', 'execute'):
        item_type = 'execute'

    db = get_db()
    if not db:
        return "Database not found", 500

    # Generate ID
    count = db.execute(
        "SELECT COUNT(*) FROM items WHERE type = ?", (item_type,)
    ).fetchone()[0]
    item_id = f"{item_type}-{count + 1:03d}"

    # Ensure items directory exists
    ITEMS_DIR.mkdir(parents=True, exist_ok=True)
    input_path = ITEMS_DIR / f"{item_id}-input.md"

    # Create input file
    input_path.write_text(f"""# {title}

**Type:** {item_type}
**Created:** {datetime.now().isoformat()}

## Description

{description or 'No description provided.'}
""")

    # Insert item
    db.execute("""
        INSERT INTO items (id, type, title, description, status, input_path)
        VALUES (?, ?, ?, ?, 'pending', ?)
    """, (item_id, item_type, title, description or None, str(input_path)))
    db.commit()
    db.close()

    return redirect('/')


@app.route('/update-item/<item_id>', methods=['POST'])
def update_item(item_id: str):
    """Update an item's status."""
    new_status = request.form.get('status')

    if new_status not in ('pending', 'claimed', 'in_progress', 'blocked', 'completed', 'failed'):
        return redirect('/')

    db = get_db()
    if not db:
        return "Database not found", 500

    update_fields = "status = ?, updated_at = datetime('now')"
    params = [new_status]

    if new_status == 'completed':
        update_fields += ", completed_at = datetime('now')"

    db.execute(f"""
        UPDATE items SET {update_fields} WHERE id = ?
    """, params + [item_id])
    db.commit()
    db.close()

    return redirect('/')


@app.route('/api/status')
def api_status():
    """JSON API for status."""
    db = get_db()
    if not db:
        return jsonify({'error': 'Database not found'}), 500

    data = {
        'sessions': [dict(r) for r in db.execute("SELECT * FROM sessions").fetchall()],
        'items': [dict(r) for r in db.execute("SELECT * FROM items").fetchall()],
        'interventions': [dict(r) for r in db.execute(
            "SELECT * FROM interventions WHERE resolved_at IS NULL"
        ).fetchall()],
        'timestamp': datetime.now().isoformat()
    }

    db.close()
    return jsonify(data)


@app.route('/api/items', methods=['GET'])
def api_items():
    """Get items, optionally filtered by status."""
    status = request.args.get('status')

    db = get_db()
    if not db:
        return jsonify({'error': 'Database not found'}), 500

    if status:
        items = db.execute("SELECT * FROM items WHERE status = ?", (status,)).fetchall()
    else:
        items = db.execute("SELECT * FROM items").fetchall()

    db.close()
    return jsonify([dict(r) for r in items])


if __name__ == '__main__':
    print(f"Starting Claude Code Orchestrator Web UI...")
    print(f"Database: {DB_PATH}")
    print(f"")
    print(f"Open http://localhost:5000 in your browser")
    print(f"")

    app.run(debug=True, port=5000, host='0.0.0.0')
