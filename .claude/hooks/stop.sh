#!/bin/bash
# Stop Hook
# Processes the prompt hook output and updates the database with new/completed items
set -e

# Determine project directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(dirname "$(dirname "$SCRIPT_DIR")")}"
DB="$PROJECT_DIR/.claude/tracker.db"
ITEMS_DIR="$PROJECT_DIR/.claude/items"

# Read JSON from stdin (this receives the prompt hook's JSON output)
INPUT=$(cat)

# Parse session ID
SESSION_ID=$(echo "$INPUT" | jq -r '.session_id // empty')

# Try to parse the structured response from the prompt hook
# The prompt hook should return JSON with decision, new_items, completed_items, summary
DECISION=$(echo "$INPUT" | jq -r '.decision // "approve"')
SUMMARY=$(echo "$INPUT" | jq -r '.summary // empty')

# Check if database exists
if [ ! -f "$DB" ]; then
    echo "Warning: Database not found at $DB" >&2
    exit 0
fi

# Escape single quotes for SQL
escape_sql() {
    echo "$1" | sed "s/'/''/g"
}

# Ensure items directory exists
mkdir -p "$ITEMS_DIR"

# Mark completed items
COMPLETED_ITEMS=$(echo "$INPUT" | jq -r '.completed_items // [] | .[]' 2>/dev/null || echo "")
COMPLETED_COUNT=0

for ITEM_ID in $COMPLETED_ITEMS; do
    if [ -n "$ITEM_ID" ]; then
        ITEM_ID_ESC=$(escape_sql "$ITEM_ID")
        sqlite3 "$DB" "
            UPDATE items
            SET status = 'completed',
                completed_at = datetime('now'),
                updated_at = datetime('now')
            WHERE id = '$ITEM_ID_ESC'
            AND status IN ('claimed', 'in_progress')
        "
        COMPLETED_COUNT=$((COMPLETED_COUNT + 1))
        echo "Completed item: $ITEM_ID"
    fi
done

# Create new items from the prompt hook analysis
NEW_ITEMS_COUNT=0

echo "$INPUT" | jq -c '.new_items // [] | .[]' 2>/dev/null | while read -r ITEM; do
    if [ -n "$ITEM" ] && [ "$ITEM" != "null" ]; then
        TYPE=$(echo "$ITEM" | jq -r '.type // "execute"')
        TITLE=$(echo "$ITEM" | jq -r '.title // "Untitled"')
        DESC=$(echo "$ITEM" | jq -r '.description // ""')
        PARENT=$(echo "$ITEM" | jq -r '.parent_id // empty')

        # Validate type
        if [[ ! "$TYPE" =~ ^(research|plan|execute)$ ]]; then
            TYPE="execute"
        fi

        # Generate unique ID
        COUNT=$(sqlite3 "$DB" "SELECT COUNT(*) FROM items WHERE type = '$TYPE'")
        ID="$TYPE-$(printf '%03d' $((COUNT + 1)))"

        # Escape values
        ID_ESC=$(escape_sql "$ID")
        TYPE_ESC=$(escape_sql "$TYPE")
        TITLE_ESC=$(escape_sql "$TITLE")
        DESC_ESC=$(escape_sql "$DESC")

        # Build parent clause
        if [ -n "$PARENT" ]; then
            PARENT_CLAUSE="'$(escape_sql "$PARENT")'"
        else
            PARENT_CLAUSE="NULL"
        fi

        # Insert the new item
        sqlite3 "$DB" "
            INSERT INTO items (id, type, title, description, parent_id, status, input_path)
            VALUES (
                '$ID_ESC',
                '$TYPE_ESC',
                '$TITLE_ESC',
                '$DESC_ESC',
                $PARENT_CLAUSE,
                'pending',
                '$ITEMS_DIR/$ID-input.md'
            )
        "

        # Create input file with description
        cat > "$ITEMS_DIR/$ID-input.md" << EOF
# $TITLE

**Type:** $TYPE
**Created:** $(date -Iseconds)

## Description

$DESC

---

*This item was automatically created from session analysis.*
EOF

        echo "Created item: $ID - $TITLE"
        NEW_ITEMS_COUNT=$((NEW_ITEMS_COUNT + 1))
    fi
done

# If session_id was provided, update the session's current item to null
if [ -n "$SESSION_ID" ]; then
    SESSION_ID_ESC=$(escape_sql "$SESSION_ID")
    sqlite3 "$DB" "
        UPDATE sessions
        SET current_item_id = NULL,
            last_seen_at = datetime('now')
        WHERE id = '$SESSION_ID_ESC'
    "
fi

# Output summary
echo ""
echo "## Stop Hook Complete"
echo ""
if [ -n "$SUMMARY" ]; then
    echo "**Summary:** $SUMMARY"
    echo ""
fi
echo "- Completed items: $COMPLETED_COUNT"
echo "- New items created: $NEW_ITEMS_COUNT"
echo ""

exit 0
