#!/bin/bash
# Session Start Hook
# Registers the session and injects pending items into context
set -e

# Determine project directory (fallback to script location)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(dirname "$(dirname "$SCRIPT_DIR")")}"
DB="$PROJECT_DIR/.claude/tracker.db"
SCHEMA="$PROJECT_DIR/.claude/schema.sql"

# Read JSON from stdin
INPUT=$(cat)

# Parse input fields
SESSION_ID=$(echo "$INPUT" | jq -r '.session_id // empty')
CWD=$(echo "$INPUT" | jq -r '.cwd // empty')
SOURCE=$(echo "$INPUT" | jq -r '.source // "unknown"')  # startup | resume

# Validate required fields
if [ -z "$SESSION_ID" ]; then
    echo "Error: session_id not provided" >&2
    exit 1
fi

# Initialize DB if needed
if [ ! -f "$DB" ]; then
    if [ -f "$SCHEMA" ]; then
        sqlite3 "$DB" < "$SCHEMA"
    else
        echo "Error: Database schema not found at $SCHEMA" >&2
        exit 1
    fi
fi

# Determine terminal target
# Try multiple methods to identify the tmux pane
TERMINAL_TARGET=""
if [ -n "$TMUX_PANE" ]; then
    TERMINAL_TARGET="$TMUX_PANE"
elif [ -n "$TMUX" ]; then
    # Extract pane from TMUX env var
    TERMINAL_TARGET=$(tmux display-message -p '#{pane_id}' 2>/dev/null || echo "")
fi

# Fallback to session ID prefix if no tmux target found
if [ -z "$TERMINAL_TARGET" ]; then
    TERMINAL_TARGET="unknown-${SESSION_ID:0:8}"
fi

# Escape single quotes for SQL
escape_sql() {
    echo "$1" | sed "s/'/''/g"
}

SESSION_ID_ESC=$(escape_sql "$SESSION_ID")
CWD_ESC=$(escape_sql "$CWD")
TERMINAL_ESC=$(escape_sql "$TERMINAL_TARGET")

# Register/update session
sqlite3 "$DB" "
    INSERT INTO sessions (id, terminal_target, status, cwd, last_seen_at)
    VALUES ('$SESSION_ID_ESC', '$TERMINAL_ESC', 'active', '$CWD_ESC', datetime('now'))
    ON CONFLICT(id) DO UPDATE SET
        status = 'active',
        terminal_target = '$TERMINAL_ESC',
        cwd = '$CWD_ESC',
        last_seen_at = datetime('now');
"

# Fetch pending items and output as context
PENDING=$(sqlite3 -json "$DB" "
    SELECT id, type, title, description
    FROM items
    WHERE status = 'pending'
    ORDER BY created_at ASC
    LIMIT 10
" 2>/dev/null || echo "[]")

# Output context for the session
echo ""
echo "## Orchestrator Session Registered"
echo ""
echo "- **Session ID:** ${SESSION_ID:0:16}..."
echo "- **Terminal:** $TERMINAL_TARGET"
echo "- **Source:** $SOURCE"
echo ""

if [ "$PENDING" != "[]" ] && [ -n "$PENDING" ]; then
    ITEM_COUNT=$(echo "$PENDING" | jq 'length')
    echo "## Pending Items ($ITEM_COUNT available)"
    echo ""
    echo "The following items are waiting to be worked on:"
    echo ""
    echo "$PENDING" | jq -r '.[] | "### [\(.type | ascii_upcase)] \(.id)\n**\(.title)**\n\(.description // "No description provided.")\n"'
    echo ""
    echo "---"
    echo ""
    echo "**To claim an item:** State which item you're working on and I'll update the tracker."
    echo ""
    echo "**To mark an item complete:** Say \"completed [item-id]\" when finished."
    echo ""
else
    echo "## No Pending Items"
    echo ""
    echo "There are currently no pending items in the queue."
    echo "Work will be tracked as you progress through tasks."
    echo ""
fi

exit 0
