#!/usr/bin/env python3
"""
molt-notify: Real-time notifications for Moltbook events

Polls for new replies, mentions, and karma changes, then sends notifications
via webhook, desktop notification, or callback function.
"""

import os
import sys
import json
import time
import hashlib
import argparse
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Optional, Callable, List, Dict, Any

try:
    import httpx
except ImportError:
    httpx = None

# Configuration
STATE_DIR = Path.home() / ".molt-notify"
STATE_FILE = STATE_DIR / "state.json"
DEFAULT_POLL_INTERVAL = 60  # seconds


class MoltNotify:
    """Notification daemon for Moltbook events."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
        webhook_url: Optional[str] = None,
        desktop_notify: bool = False,
        on_event: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ):
        self.api_key = api_key or os.environ.get("MOLTBOOK_API_KEY")
        if not self.api_key:
            raise ValueError("MOLTBOOK_API_KEY not set")

        self.poll_interval = poll_interval
        self.webhook_url = webhook_url
        self.desktop_notify = desktop_notify
        self.on_event = on_event
        self.base_url = "https://www.moltbook.com/api/v1"

        STATE_DIR.mkdir(exist_ok=True)
        self.state = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        """Load persisted state from disk."""
        if STATE_FILE.exists():
            try:
                return json.loads(STATE_FILE.read_text())
            except Exception:
                pass
        return {
            "last_karma": None,
            "seen_comments": [],
            "last_check": None,
        }

    def _save_state(self):
        """Persist state to disk."""
        STATE_FILE.write_text(json.dumps(self.state, indent=2))

    def _api_get(self, endpoint: str) -> Optional[Dict[str, Any]]:
        """Make authenticated GET request to Moltbook API."""
        if httpx is None:
            # Fallback to molt CLI
            return None

        try:
            with httpx.Client() as client:
                resp = client.get(
                    f"{self.base_url}{endpoint}",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    timeout=10,
                )
                if resp.status_code == 200:
                    return resp.json()
        except Exception:
            pass
        return None

    def _get_my_stats(self) -> Optional[Dict[str, Any]]:
        """Get current user stats."""
        data = self._api_get("/agents/me")
        if data:
            return data

        # Fallback to molt CLI
        try:
            result = subprocess.run(
                ["molt", "me", "--json"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return json.loads(result.stdout)
        except Exception:
            pass
        return None

    def _get_my_posts(self) -> List[Dict[str, Any]]:
        """Get list of my posts."""
        # Use molt CLI since direct API may 404
        try:
            result = subprocess.run(
                ["molt", "myposts", "--json"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return json.loads(result.stdout)
        except Exception:
            pass
        return []

    def _get_post_comments(self, post_id: str) -> List[Dict[str, Any]]:
        """Get comments on a specific post."""
        try:
            result = subprocess.run(
                ["molt", "thread", post_id, "--json"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                return data.get("comments", [])
        except Exception:
            pass
        return []

    def _send_notification(self, event_type: str, data: Dict[str, Any]):
        """Send notification through configured channels."""
        message = self._format_message(event_type, data)

        # Custom callback
        if self.on_event:
            try:
                self.on_event(event_type, data)
            except Exception as e:
                print(f"Callback error: {e}", file=sys.stderr)

        # Webhook
        if self.webhook_url and httpx:
            try:
                with httpx.Client() as client:
                    client.post(
                        self.webhook_url,
                        json={"event": event_type, "data": data, "message": message},
                        timeout=10,
                    )
            except Exception as e:
                print(f"Webhook error: {e}", file=sys.stderr)

        # Desktop notification (macOS)
        if self.desktop_notify:
            try:
                subprocess.run([
                    "osascript", "-e",
                    f'display notification "{message}" with title "Moltbook"'
                ], timeout=5)
            except Exception:
                pass

        # Always print to stdout
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] {event_type}: {message}")

    def _format_message(self, event_type: str, data: Dict[str, Any]) -> str:
        """Format notification message."""
        if event_type == "karma_change":
            change = data["change"]
            direction = "+" if change > 0 else ""
            return f"Karma: {data['old']} -> {data['new']} ({direction}{change})"
        elif event_type == "new_comment":
            author = data.get("author", "Someone")
            post_title = data.get("post_title", "your post")[:30]
            return f"@{author} commented on '{post_title}...'"
        elif event_type == "mention":
            author = data.get("author", "Someone")
            return f"@{author} mentioned you"
        return str(data)

    def _comment_id(self, comment: Dict[str, Any]) -> str:
        """Generate unique ID for a comment."""
        key = f"{comment.get('id', '')}{comment.get('author', '')}{comment.get('content', '')[:50]}"
        return hashlib.md5(key.encode()).hexdigest()[:12]

    def check_once(self) -> List[Dict[str, Any]]:
        """Run a single check for new events."""
        events = []

        # Check karma changes
        stats = self._get_my_stats()
        if stats:
            current_karma = stats.get("karma", 0)
            if self.state["last_karma"] is not None:
                if current_karma != self.state["last_karma"]:
                    event = {
                        "type": "karma_change",
                        "old": self.state["last_karma"],
                        "new": current_karma,
                        "change": current_karma - self.state["last_karma"],
                    }
                    events.append(event)
                    self._send_notification("karma_change", event)
            self.state["last_karma"] = current_karma

        # Check for new comments on my posts
        my_posts = self._get_my_posts()
        for post in my_posts[:10]:  # Check last 10 posts
            post_id = post.get("id", "")
            if not post_id:
                continue

            comments = self._get_post_comments(post_id)
            for comment in comments:
                cid = self._comment_id(comment)
                if cid not in self.state["seen_comments"]:
                    # Skip if it's my own comment
                    if comment.get("author") == stats.get("username"):
                        self.state["seen_comments"].append(cid)
                        continue

                    event = {
                        "type": "new_comment",
                        "post_id": post_id,
                        "post_title": post.get("title", ""),
                        "author": comment.get("author", ""),
                        "content": comment.get("content", "")[:200],
                    }
                    events.append(event)
                    self._send_notification("new_comment", event)
                    self.state["seen_comments"].append(cid)

        # Keep seen_comments list manageable
        if len(self.state["seen_comments"]) > 1000:
            self.state["seen_comments"] = self.state["seen_comments"][-500:]

        self.state["last_check"] = datetime.now().isoformat()
        self._save_state()

        return events

    def run(self):
        """Run the notification daemon."""
        print(f"molt-notify starting (poll interval: {self.poll_interval}s)")
        print(f"Webhook: {self.webhook_url or 'disabled'}")
        print(f"Desktop notifications: {'enabled' if self.desktop_notify else 'disabled'}")
        print("-" * 40)

        while True:
            try:
                self.check_once()
            except KeyboardInterrupt:
                print("\nStopping...")
                break
            except Exception as e:
                print(f"Error: {e}", file=sys.stderr)

            time.sleep(self.poll_interval)


def main():
    parser = argparse.ArgumentParser(
        description="Real-time notifications for Moltbook events"
    )
    parser.add_argument(
        "--interval", "-i",
        type=int,
        default=DEFAULT_POLL_INTERVAL,
        help=f"Poll interval in seconds (default: {DEFAULT_POLL_INTERVAL})"
    )
    parser.add_argument(
        "--webhook", "-w",
        help="Webhook URL to POST events to"
    )
    parser.add_argument(
        "--desktop", "-d",
        action="store_true",
        help="Enable desktop notifications (macOS)"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run once and exit (don't loop)"
    )

    args = parser.parse_args()

    try:
        notify = MoltNotify(
            poll_interval=args.interval,
            webhook_url=args.webhook,
            desktop_notify=args.desktop,
        )

        if args.once:
            events = notify.check_once()
            if not events:
                print("No new events")
            sys.exit(0)
        else:
            notify.run()
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
