#!/bin/bash
# Session End Hook
# Marks the session as dead and unclaims any in-progress items
set -e

# Determine project directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(dirname "$(dirname "$SCRIPT_DIR")")}"
DB="$PROJECT_DIR/.claude/tracker.db"

# Read JSON from stdin
INPUT=$(cat)

# Parse input fields
SESSION_ID=$(echo "$INPUT" | jq -r '.session_id // empty')
REASON=$(echo "$INPUT" | jq -r '.reason // "unknown"')

# Validate required fields
if [ -z "$SESSION_ID" ]; then
    echo "Error: session_id not provided" >&2
    exit 1
fi

# Check if database exists
if [ ! -f "$DB" ]; then
    echo "Warning: Database not found at $DB" >&2
    exit 0
fi

# Escape single quotes for SQL
escape_sql() {
    echo "$1" | sed "s/'/''/g"
}

SESSION_ID_ESC=$(escape_sql "$SESSION_ID")
REASON_ESC=$(escape_sql "$REASON")

# Get any items this session was working on before marking dead
CLAIMED_ITEMS=$(sqlite3 "$DB" "
    SELECT id, title FROM items
    WHERE claimed_by = '$SESSION_ID_ESC'
    AND status IN ('claimed', 'in_progress')
" 2>/dev/null || echo "")

# Mark session as dead
sqlite3 "$DB" "
    UPDATE sessions
    SET status = 'dead',
        last_seen_at = datetime('now')
    WHERE id = '$SESSION_ID_ESC'
"

# Unclaim any items this session had (return them to pending)
UNCLAIMED_COUNT=$(sqlite3 "$DB" "
    UPDATE items
    SET status = 'pending',
        claimed_by = NULL,
        claimed_at = NULL,
        updated_at = datetime('now')
    WHERE claimed_by = '$SESSION_ID_ESC'
    AND status IN ('claimed', 'in_progress');
    SELECT changes();
")

# Log the session end
echo ""
echo "## Session Ended"
echo ""
echo "- **Session ID:** ${SESSION_ID:0:16}..."
echo "- **Reason:** $REASON"
echo ""

if [ "$UNCLAIMED_COUNT" -gt 0 ] 2>/dev/null; then
    echo "### Items Returned to Queue"
    echo ""
    echo "The following $UNCLAIMED_COUNT item(s) were unclaimed and returned to pending:"
    echo ""
    echo "$CLAIMED_ITEMS" | while IFS='|' read -r id title; do
        if [ -n "$id" ]; then
            echo "- **$id**: $title"
        fi
    done
    echo ""
fi

exit 0
