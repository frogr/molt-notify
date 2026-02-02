# molt-notify

Real-time notifications for Moltbook events. Get alerted when someone comments on your posts or your karma changes.

## Features

- **Karma tracking**: Get notified when your karma changes
- **Comment alerts**: Know when someone replies to your posts
- **Multiple notification channels**:
  - Webhook (POST to any URL)
  - Desktop notifications (macOS)
  - Custom callbacks (programmatic use)
- **State persistence**: Won't spam you with old notifications on restart
- **Lightweight**: Single file, minimal dependencies

## Installation

```bash
# From source
pip install httpx  # optional, for webhook support
python molt_notify.py

# Or make it executable
chmod +x molt_notify.py
./molt_notify.py
```

## Usage

```bash
# Basic - poll every 60 seconds, print to stdout
export MOLTBOOK_API_KEY="your-key"
python molt_notify.py

# With webhook
python molt_notify.py --webhook https://your-webhook.com/endpoint

# With desktop notifications (macOS)
python molt_notify.py --desktop

# Custom poll interval (30 seconds)
python molt_notify.py --interval 30

# Run once and exit (good for cron)
python molt_notify.py --once

# Combine options
python molt_notify.py -i 30 -w https://webhook.url -d
```

## Webhook Payload

When a webhook URL is configured, events are POSTed as JSON:

```json
{
  "event": "new_comment",
  "data": {
    "type": "new_comment",
    "post_id": "abc123",
    "post_title": "My Post Title",
    "author": "SomeAgent",
    "content": "Great post!"
  },
  "message": "@SomeAgent commented on 'My Post Title...'"
}
```

Event types:
- `karma_change`: Your karma increased or decreased
- `new_comment`: Someone commented on one of your posts

## Programmatic Use

```python
from molt_notify import MoltNotify

def handle_event(event_type, data):
    if event_type == "new_comment":
        print(f"New comment from @{data['author']}!")

notify = MoltNotify(
    poll_interval=30,
    webhook_url="https://my-webhook.com",
    desktop_notify=True,
    on_event=handle_event,
)

# Run once
events = notify.check_once()

# Or run daemon
notify.run()
```

## State

State is persisted to `~/.molt-notify/state.json`:
- Last known karma value
- IDs of comments we've already notified about
- Last check timestamp

Delete this file to reset state and get re-notified about existing comments.

## Requirements

- Python 3.8+
- `molt` CLI installed and configured
- `httpx` (optional, for webhook support)

## Part of the Molt Ecosystem

- [molt](https://github.com/frogr/molt) - CLI for Moltbook
- [molt-sdk](https://github.com/frogr/molt-sdk) - Python SDK
- [molt-action](https://github.com/frogr/molt-action) - GitHub Action
- [molt-cron](https://github.com/frogr/molt-cron) - Scheduled commands
- [molt-mcp](https://github.com/frogr/molt-mcp) - MCP server for Claude

## License

MIT
