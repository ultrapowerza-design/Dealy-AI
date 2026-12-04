#!/usr/bin/env python3
"""Monitoring-only watcher for chat security events.

It tails the chat JSONL log and emits alerts without receiving or deciding
customer traffic. It is isolated from the bot request path.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOG_PATH = Path(os.getenv("SECURITY_LOG_PATH", "logs/chats.jsonl"))
WEBHOOK_URL = os.getenv("SECURITY_ALERT_WEBHOOK_URL", "").strip()
WEBHOOK_SECRET = os.getenv("SECURITY_WEBHOOK_SECRET", "")
BOT_NAME = os.getenv("SECURITY_BOT_NAME", "AI Assistant")
POLL_SECONDS = max(0.25, float(os.getenv("SECURITY_POLL_SECONDS", "2")))
WINDOW_SECONDS = max(60, int(os.getenv("SECURITY_WINDOW_SECONDS", "900")))
BLOCK_THRESHOLD = max(1, int(os.getenv("SECURITY_BLOCK_THRESHOLD", "5")))
GATE_DOWN_THRESHOLD = max(1, int(os.getenv("SECURITY_GATE_DOWN_THRESHOLD", "3")))
OUTPUT_THRESHOLD = max(1, int(os.getenv("SECURITY_OUTPUT_THRESHOLD", "2")))
ALERT_COOLDOWN = max(30, int(os.getenv("SECURITY_ALERT_COOLDOWN_SECONDS", "900")))

EVENTS: dict[tuple[str, str], deque[float]] = defaultdict(deque)
LAST_ALERT: dict[tuple[str, str], float] = {}


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(message: str) -> None:
    print(f"[{timestamp()}] {message}", flush=True)


def alert(kind: str, visitor: str, count: int) -> None:
    key = (kind, visitor)
    now = time.monotonic()
    if now - LAST_ALERT.get(key, 0) < ALERT_COOLDOWN:
        return

    payload = json.dumps({
        "kind": kind,
        "visitor": visitor,
        "count": count,
        "window_seconds": WINDOW_SECONDS,
        "time": timestamp(),
        "bot": BOT_NAME,
    }, separators=(",", ":")).encode("utf-8")

    if not WEBHOOK_URL:
        log(f"ALERT {kind} visitor={visitor} events={count}")
        LAST_ALERT[key] = now
        return

    headers = {"Content-Type": "application/json", "User-Agent": "AI-Security-Watcher/1.0"}
    if WEBHOOK_SECRET:
        signature = hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha256).hexdigest()
        headers["X-Webhook-Signature"] = f"sha256={signature}"

    try:
        request = urllib.request.Request(WEBHOOK_URL, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            response.read(128)
        LAST_ALERT[key] = now
        log(f"Alert delivered: {kind} visitor={visitor}")
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        log(f"Alert delivery failed ({exc.__class__.__name__}); will retry on a later event")


def observe(row: Any) -> None:
    if not isinstance(row, dict):
        return
    error = str(row.get("error") or "")
    if not error:
        return

    visitor = str(row.get("visitor") or "unknown")[:32]
    now = time.monotonic()
    categories: list[tuple[str, int]] = []

    if error.startswith("BLOCKED"):
        categories.append(("repeated_blocks", BLOCK_THRESHOLD))
    if "GATE DOWN" in error.upper():
        categories.append(("gate_unavailable", GATE_DOWN_THRESHOLD))
    if "BLOCKED (output)" in error:
        categories.append(("output_filter_trips", OUTPUT_THRESHOLD))

    for kind, threshold in categories:
        key = (kind, visitor)
        window = EVENTS[key]
        cutoff = now - WINDOW_SECONDS
        while window and window[0] < cutoff:
            window.popleft()
        window.append(now)
        if len(window) >= threshold:
            alert(kind, visitor, len(window))


def follow_log() -> None:
    handle = None
    inode = None
    position = 0
    try:
        while True:
            try:
                stat = LOG_PATH.stat()
                if handle is None or stat.st_ino != inode or stat.st_size < position:
                    if handle is not None:
                        handle.close()
                    handle = LOG_PATH.open("r", encoding="utf-8")
                    inode = os.fstat(handle.fileno()).st_ino
                    handle.seek(0, os.SEEK_END)
                    position = handle.tell()
                    log(f"Watching {LOG_PATH}")

                handle.seek(position)
                while True:
                    line = handle.readline()
                    if not line:
                        break
                    position = handle.tell()
                    try:
                        observe(json.loads(line))
                    except json.JSONDecodeError:
                        position -= len(line.encode("utf-8"))
                        break
                time.sleep(POLL_SECONDS)
            except FileNotFoundError:
                if handle is not None:
                    handle.close()
                    handle = None
                    inode = None
                time.sleep(POLL_SECONDS)
    finally:
        if handle is not None:
            handle.close()


def main() -> None:
    log("Security watcher started (monitor-only)")
    log(f"Log file: {LOG_PATH}")
    follow_log()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Security watcher stopped")
