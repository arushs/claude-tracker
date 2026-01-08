#!/bin/bash
# Claude Code Distributed Orchestrator Setup Script
set -e

# Determine project directory
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$(pwd)}"
CLAUDE_DIR="$PROJECT_DIR/.claude"

echo "================================================"
echo "  Claude Code Distributed Orchestrator Setup"
echo "================================================"
echo ""
echo "Project directory: $PROJECT_DIR"
echo ""

# Create directories
echo "Creating directory structure..."
mkdir -p "$CLAUDE_DIR/hooks"
mkdir -p "$CLAUDE_DIR/items"
mkdir -p "$CLAUDE_DIR/interventions"
echo "  ✓ Created $CLAUDE_DIR/hooks/"
echo "  ✓ Created $CLAUDE_DIR/items/"
echo "  ✓ Created $CLAUDE_DIR/interventions/"

# Check for schema file
if [ ! -f "$CLAUDE_DIR/schema.sql" ]; then
    echo ""
    echo "ERROR: schema.sql not found at $CLAUDE_DIR/schema.sql"
    echo "Please ensure the schema file exists before running setup."
    exit 1
fi

# Initialize database
echo ""
echo "Initializing database..."
sqlite3 "$CLAUDE_DIR/tracker.db" < "$CLAUDE_DIR/schema.sql"
echo "  ✓ Database initialized at $CLAUDE_DIR/tracker.db"

# Make hook scripts executable
echo ""
echo "Setting hook script permissions..."
for script in "$CLAUDE_DIR/hooks/"*.sh; do
    if [ -f "$script" ]; then
        chmod +x "$script"
        echo "  ✓ Made $(basename "$script") executable"
    fi
done

# Verify installation
echo ""
echo "Verifying installation..."
TABLES=$(sqlite3 "$CLAUDE_DIR/tracker.db" "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
echo "  Tables created: $(echo $TABLES | tr '\n' ' ')"

echo ""
echo "================================================"
echo "  Setup Complete!"
echo "================================================"
echo ""
echo "Next steps:"
echo ""
echo "1. Add hooks to your Claude Code settings:"
echo "   - Project level: $CLAUDE_DIR/settings.json"
echo "   - User level: ~/.claude/settings.json"
echo ""
echo "2. Start the watcher (terminal mode):"
echo "   python3 watcher.py"
echo ""
echo "3. Or start the web UI:"
echo "   python3 watcher_web.py"
echo "   Open http://localhost:5000"
echo ""
echo "4. Start Claude Code sessions in tmux panes"
echo "   The orchestrator will track them automatically"
echo ""
