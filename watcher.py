#!/usr/bin/env python3
"""
Claude Code Orchestrator - Terminal Watcher

A daemon that:
1. Polls the database for unresolved interventions
2. Displays them in the terminal
3. Accepts your response
4. Writes response to file + database
5. Sends tmux keys to wake the agent
"""

import sqlite3
import subprocess
import time
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Tuple, Any

# Configuration
PROJECT_DIR = Path(os.environ.get('CLAUDE_PROJECT_DIR', os.getcwd()))
DB_PATH = PROJECT_DIR / '.claude' / 'tracker.db'
INTERVENTIONS_DIR = PROJECT_DIR / '.claude' / 'interventions'
POLL_INTERVAL = 2  # seconds


class Colors:
    """ANSI color codes for terminal output."""
    RESET = '\033[0m'
    BOLD = '\033[1m'
    DIM = '\033[2m'

    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    WHITE = '\033[97m'

    BG_RED = '\033[41m'
    BG_GREEN = '\033[42m'
    BG_YELLOW = '\033[43m'
    BG_BLUE = '\033[44m'


def get_db() -> sqlite3.Connection:
    """Get a database connection."""
    if not DB_PATH.exists():
        print(f"{Colors.RED}Error: Database not found at {DB_PATH}{Colors.RESET}")
        print(f"Run ./setup.sh first to initialize the orchestrator.")
        sys.exit(1)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_pending_interventions(db: sqlite3.Connection) -> List[sqlite3.Row]:
    """Get all unresolved interventions."""
    cursor = db.execute("""
        SELECT i.id, i.session_id, i.item_id, i.notification_type,
               i.message, i.created_at, s.terminal_target
        FROM interventions i
        JOIN sessions s ON i.session_id = s.id
        WHERE i.resolved_at IS NULL
        ORDER BY i.created_at ASC
    """)
    return cursor.fetchall()


def get_sessions(db: sqlite3.Connection) -> List[sqlite3.Row]:
    """Get all active sessions."""
    cursor = db.execute("""
        SELECT id, terminal_target, status, cwd, current_item_id,
               created_at, last_seen_at
        FROM sessions
        WHERE status = 'active'
        ORDER BY last_seen_at DESC
    """)
    return cursor.fetchall()


def get_items_by_status(db: sqlite3.Connection, status: str) -> List[sqlite3.Row]:
    """Get items filtered by status."""
    cursor = db.execute("""
        SELECT id, type, title, description, claimed_by, status
        FROM items
        WHERE status = ?
        ORDER BY updated_at DESC
    """, (status,))
    return cursor.fetchall()


def resolve_intervention(
    db: sqlite3.Connection,
    intervention_id: int,
    response: str,
    terminal_target: Optional[str]
) -> bool:
    """Resolve an intervention with a response."""
    # Ensure interventions directory exists
    INTERVENTIONS_DIR.mkdir(parents=True, exist_ok=True)

    # Write response to file
    response_path = INTERVENTIONS_DIR / f"{intervention_id}-response.md"
    response_path.write_text(response)

    # Update database
    db.execute("""
        UPDATE interventions
        SET response = ?,
            response_path = ?,
            resolved_at = datetime('now')
        WHERE id = ?
    """, (response, str(response_path), intervention_id))
    db.commit()

    # Send tmux keys to wake the agent
    if terminal_target and terminal_target != 'unknown' and not terminal_target.startswith('unknown-'):
        message = f"Response ready at {response_path}. Please continue with the task."
        try:
            subprocess.run(
                ['tmux', 'send-keys', '-t', terminal_target, message, 'Enter'],
                check=True,
                capture_output=True
            )
            return True
        except subprocess.CalledProcessError as e:
            print(f"{Colors.YELLOW}Warning: Could not send to tmux: {e}{Colors.RESET}")
            return False
        except FileNotFoundError:
            print(f"{Colors.YELLOW}Warning: tmux not found{Colors.RESET}")
            return False

    return False


def clear_screen():
    """Clear the terminal screen."""
    os.system('clear' if os.name != 'nt' else 'cls')


def display_header():
    """Display the watcher header."""
    print(f"{Colors.BOLD}{Colors.CYAN}")
    print("=" * 60)
    print("  CLAUDE CODE DISTRIBUTED ORCHESTRATOR")
    print("=" * 60)
    print(f"{Colors.RESET}")
    print(f"{Colors.DIM}Database: {DB_PATH}{Colors.RESET}")
    print(f"{Colors.DIM}Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}{Colors.RESET}")
    print()


def display_sessions(db: sqlite3.Connection):
    """Display active sessions."""
    sessions = get_sessions(db)

    print(f"{Colors.BOLD}{Colors.BLUE}SESSIONS{Colors.RESET} ({len(sessions)} active)")
    print("-" * 50)

    if not sessions:
        print(f"  {Colors.DIM}No active sessions{Colors.RESET}")
    else:
        for s in sessions:
            session_id = s['id'][:12] + '...'
            terminal = s['terminal_target'] or 'unknown'
            item = s['current_item_id'] or 'none'
            last_seen = s['last_seen_at']

            print(f"  {Colors.GREEN}{session_id}{Colors.RESET}")
            print(f"    Terminal: {terminal}")
            print(f"    Working on: {item}")
            print(f"    Last seen: {last_seen}")

    print()


def display_items(db: sqlite3.Connection):
    """Display items by status."""
    status_colors = {
        'in_progress': Colors.BLUE,
        'pending': Colors.YELLOW,
        'blocked': Colors.RED,
        'claimed': Colors.CYAN,
        'completed': Colors.GREEN,
        'failed': Colors.RED,
    }

    type_badges = {
        'research': f"{Colors.MAGENTA}[R]{Colors.RESET}",
        'plan': f"{Colors.YELLOW}[P]{Colors.RESET}",
        'execute': f"{Colors.GREEN}[E]{Colors.RESET}",
    }

    for status in ['in_progress', 'pending', 'blocked', 'claimed']:
        items = get_items_by_status(db, status)

        if items:
            color = status_colors.get(status, Colors.WHITE)
            print(f"{Colors.BOLD}{color}{status.upper()}{Colors.RESET} ({len(items)})")
            print("-" * 50)

            for item in items:
                badge = type_badges.get(item['type'], '[?]')
                title = item['title'][:40] + '...' if len(item['title']) > 40 else item['title']

                print(f"  {badge} {Colors.BOLD}{item['id']}{Colors.RESET}: {title}")

                if item['claimed_by']:
                    print(f"      {Colors.DIM}Claimed by: {item['claimed_by'][:12]}...{Colors.RESET}")

            print()


def display_intervention(intervention: sqlite3.Row):
    """Display a single intervention that needs attention."""
    print(f"{Colors.BG_YELLOW}{Colors.BOLD}")
    print("!" * 60)
    print("  INTERVENTION NEEDED")
    print("!" * 60)
    print(f"{Colors.RESET}")
    print()

    print(f"{Colors.BOLD}Intervention ID:{Colors.RESET} {intervention['id']}")
    print(f"{Colors.BOLD}Session:{Colors.RESET} {intervention['session_id'][:20]}...")
    print(f"{Colors.BOLD}Type:{Colors.RESET} {intervention['notification_type']}")
    print(f"{Colors.BOLD}Terminal:{Colors.RESET} {intervention['terminal_target']}")

    if intervention['item_id']:
        print(f"{Colors.BOLD}Related Item:{Colors.RESET} {intervention['item_id']}")

    print(f"{Colors.BOLD}Created:{Colors.RESET} {intervention['created_at']}")
    print()

    print(f"{Colors.BOLD}Message:{Colors.RESET}")
    print("-" * 50)
    print(intervention['message'])
    print("-" * 50)
    print()


def display_status(db: sqlite3.Connection):
    """Display the full status screen."""
    clear_screen()
    display_header()
    display_sessions(db)
    display_items(db)


def add_item_interactive(db: sqlite3.Connection):
    """Interactively add a new item."""
    print(f"\n{Colors.BOLD}Add New Item{Colors.RESET}")
    print("-" * 30)

    # Get type
    print("Type (research/plan/execute): ", end="")
    item_type = input().strip().lower()
    if item_type not in ('research', 'plan', 'execute'):
        print(f"{Colors.RED}Invalid type. Must be research, plan, or execute.{Colors.RESET}")
        return

    # Get title
    print("Title: ", end="")
    title = input().strip()
    if not title:
        print(f"{Colors.RED}Title is required.{Colors.RESET}")
        return

    # Get description (optional)
    print("Description (optional): ", end="")
    description = input().strip()

    # Generate ID
    count = db.execute(
        "SELECT COUNT(*) FROM items WHERE type = ?", (item_type,)
    ).fetchone()[0]
    item_id = f"{item_type}-{count + 1:03d}"

    # Insert item
    db.execute("""
        INSERT INTO items (id, type, title, description, status)
        VALUES (?, ?, ?, ?, 'pending')
    """, (item_id, item_type, title, description or None))
    db.commit()

    print(f"\n{Colors.GREEN}Created item: {item_id}{Colors.RESET}")
    time.sleep(1)


def show_help():
    """Display help information."""
    print(f"""
{Colors.BOLD}Commands:{Colors.RESET}
  [response]  - Type a response to resolve the current intervention
  /add        - Add a new item to the queue
  /status     - Show current status
  /help       - Show this help message
  /quit       - Exit the watcher
  Ctrl+C      - Exit the watcher

{Colors.BOLD}Item Types:{Colors.RESET}
  research    - Investigation, learning, exploration
  plan        - Design, architecture, decision-making
  execute     - Implementation, coding, fixing
""")
    input("Press Enter to continue...")


def main():
    """Main watcher loop."""
    print(f"{Colors.BOLD}Starting Claude Code Orchestrator Watcher...{Colors.RESET}")
    print(f"Database: {DB_PATH}")
    print(f"Poll interval: {POLL_INTERVAL}s")
    print()

    try:
        while True:
            db = get_db()

            # Check for pending interventions
            interventions = get_pending_interventions(db)

            if interventions:
                # Handle interventions one at a time
                for inv in interventions:
                    display_status(db)
                    display_intervention(inv)

                    print(f"{Colors.CYAN}Enter response (or /help for commands):{Colors.RESET}")
                    print("> ", end="")

                    try:
                        response = input()
                    except EOFError:
                        print("\nExiting watcher.")
                        return

                    response = response.strip()

                    if response == '/quit':
                        print("\nExiting watcher.")
                        return
                    elif response == '/help':
                        show_help()
                    elif response == '/add':
                        add_item_interactive(db)
                    elif response == '/status':
                        pass  # Will refresh on next iteration
                    elif response:
                        # Resolve the intervention
                        sent = resolve_intervention(
                            db,
                            inv['id'],
                            response,
                            inv['terminal_target']
                        )

                        if sent:
                            print(f"{Colors.GREEN}Response sent to {inv['terminal_target']}{Colors.RESET}")
                        else:
                            response_path = INTERVENTIONS_DIR / f"{inv['id']}-response.md"
                            print(f"{Colors.YELLOW}Response saved to {response_path}{Colors.RESET}")

                        print()
                        time.sleep(1)
            else:
                # No interventions, show status
                display_status(db)
                print(f"{Colors.DIM}[Watching for interventions... press Ctrl+C to exit]{Colors.RESET}")
                print(f"{Colors.DIM}[Type /add to add items, /help for commands]{Colors.RESET}")

            db.close()
            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Exiting watcher.{Colors.RESET}")


if __name__ == "__main__":
    main()
