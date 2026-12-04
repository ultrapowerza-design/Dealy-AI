# Security watcher (monitor-only)

This optional Python worker tails the chat JSONL log and emits alerts. It is outside the customer request path and never allows or blocks a chat message.

## Run

```sh
python3 security-watcher/watcher/security_watcher.py
```

## Optional webhook

Set `SECURITY_ALERT_WEBHOOK_URL` and `SECURITY_WEBHOOK_SECRET`. The webhook receives event category, visitor fingerprint, count, time, window, and bot name only. It never receives message text or replies.

Without a webhook, alerts print to the watcher console.

## Settings

- `SECURITY_LOG_PATH` — default `logs/chats.jsonl`
- `SECURITY_BOT_NAME` — default `AI Assistant`
- `SECURITY_WINDOW_SECONDS` — default `900`
- `SECURITY_BLOCK_THRESHOLD` — default `5`
- `SECURITY_GATE_DOWN_THRESHOLD` — default `3`
- `SECURITY_OUTPUT_THRESHOLD` — default `2`
- `SECURITY_ALERT_COOLDOWN_SECONDS` — default `900`
- `SECURITY_POLL_SECONDS` — default `2`

Mount the log read-only and do not give the watcher Groq, WooCommerce, or `.env` credentials.
