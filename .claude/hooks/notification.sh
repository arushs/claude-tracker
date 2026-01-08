#!/bin/bash
# Notification Hook
# Captures interventions when Claude needs human input
set -e

# Determine project directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(dirname "$(dirname "$SCRIPT_DIR")")}"
DB="$PROJECT_DIR/.claude/tracker.db"
SCHEMA="$PROJECT_DIR/.claude/schema.sql"

# Read JSON from stdin
INPUT=$(cat)

# Parse input fields
SESSION_ID=$(echo "$INPUT" | jq -r '.session_id // empty')
MESSAGE=$(echo "$INPUT" | jq -r '.message // empty')
NOTIFICATION_TYPE=$(echo "$INPUT" | jq -r '.notification_type // "unknown"')

# Validate required fields
if [ -z "$SESSION_ID" ]; then
    echo "Error: session_id not provided" >&2
    exit 1
fi

if [ -z "$MESSAGE" ]; then
    echo "Error: message not provided" >&2
    exit 1
fi

# Initialize DB if needed
if [ ! -f "$DB" ]; then
    if [ -f "$SCHEMA" ]; then
        sqlite3 "$DB" < "$SCHEMA"
    else
        echo "Error: Database not found and schema unavailable" >&2
        exit 1
    fi
fi

# Escape single quotes for SQL
escape_sql() {
    echo "$1" | sed "s/'/''/g"
}

SESSION_ID_ESC=$(escape_sql "$SESSION_ID")
MESSAGE_ESC=$(escape_sql "$MESSAGE")
NOTIFICATION_TYPE_ESC=$(escape_sql "$NOTIFICATION_TYPE")

# Get current item for this session (if any)
CURRENT_ITEM=$(sqlite3 "$DB" "
    SELECT current_item_id FROM sessions WHERE id = '$SESSION_ID_ESC'
" 2>/dev/null || echo "")

# Build item_id clause
if [ -n "$CURRENT_ITEM" ] && [ "$CURRENT_ITEM" != "" ]; then
    ITEM_CLAUSE="'$(escape_sql "$CURRENT_ITEM")'"
else
    ITEM_CLAUSE="NULL"
fi

# Create intervention record
INTERVENTION_ID=$(sqlite3 "$DB" "
    INSERT INTO interventions (session_id, item_id, notification_type, message)
    VALUES (
        '$SESSION_ID_ESC',
        $ITEM_CLAUSE,
        '$NOTIFICATION_TYPE_ESC',
        '$MESSAGE_ESC'
    );
    SELECT last_insert_rowid();
")

# Update session last_seen timestamp
sqlite3 "$DB" "
    UPDATE sessions
    SET last_seen_at = datetime('now')
    WHERE id = '$SESSION_ID_ESC'
"

# Log the intervention creation
echo ""
echo "## Intervention Created"
echo ""
echo "- **Intervention ID:** $INTERVENTION_ID"
echo "- **Session:** ${SESSION_ID:0:16}..."
echo "- **Type:** $NOTIFICATION_TYPE"
if [ -n "$CURRENT_ITEM" ]; then
    echo "- **Related Item:** $CURRENT_ITEM"
fi
echo ""
echo "The watcher will notify you of this intervention."
echo ""

exit 0
