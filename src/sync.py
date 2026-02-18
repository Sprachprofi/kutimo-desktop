"""Server sync for Kutimo desktop app.

Handles credential loading, JWT authentication, bidirectional data sync,
goal fetching, and periodic polling via presigned S3 URLs.
"""

import csv
import io
import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).parent.parent
CREDENTIALS_FILE = ROOT_DIR / "kutimo-credentials.json"
SYNC_STATE_FILE = ROOT_DIR / "sync_state.json"
TIMESTAMPS_FILE = ROOT_DIR / "habits_timestamps.json"
GOALS_FILE = ROOT_DIR / "goals.csv"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Credentials ──────────────────────────────────────────────────────

def load_credentials() -> dict | None:
    """Load kutimo-credentials.json. Returns None if not found or invalid."""
    if not CREDENTIALS_FILE.exists():
        return None
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        with open(CREDENTIALS_FILE, "r", encoding="utf-8") as f:
            creds = json.load(f)
        if creds.get("type") != "kutimo_desktop_credentials" or creds.get("version") != 1:
            logger.warning("Invalid credentials file format")
            return None
        private_key = load_pem_private_key(creds["privateKey"].encode(), password=None)
        return {
            "email": creds["email"],
            "server_url": creds["serverUrl"].rstrip("/"),
            "private_key": private_key,
        }
    except Exception as e:
        logger.warning("Failed to load credentials: %s", e)
        return None


# ── JWT ──────────────────────────────────────────────────────────────

def create_auth_token(email: str, private_key) -> str:
    import jwt

    now = int(time.time())
    payload = {
        "sub": email,
        "iat": now,
        "exp": now + 300,
    }
    return jwt.encode(payload, private_key, algorithm="RS256")


def _auth_headers(creds: dict) -> dict:
    return {
        "Authorization": f"Bearer {create_auth_token(creds['email'], creds['private_key'])}",
        "Content-Type": "application/json",
    }


# ── Sync state persistence ──────────────────────────────────────────

def load_sync_state() -> dict:
    if SYNC_STATE_FILE.exists():
        try:
            with open(SYNC_STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def save_sync_state(state: dict):
    with open(SYNC_STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


# ── Timestamps persistence ──────────────────────────────────────────

def load_timestamps() -> dict:
    """Load per-record updated_at timestamps. Keys are "date:habit_key"."""
    if TIMESTAMPS_FILE.exists():
        try:
            with open(TIMESTAMPS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def save_timestamps(timestamps: dict):
    with open(TIMESTAMPS_FILE, "w", encoding="utf-8") as f:
        json.dump(timestamps, f, indent=2)


def record_change(timestamps: dict, date: str, habit_key: str):
    """Record current UTC time for a local change."""
    timestamps[f"{date}:{habit_key}"] = now_iso()


# ── Goals ────────────────────────────────────────────────────────────

def parse_goals_csv(csv_text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(csv_text))
    goals = []
    for row in reader:
        goals.append({
            "key": row["key"].strip(),
            "name": row["name"].strip(),
            "emoji": row["emoji"].strip(),
            "goal": int(row["goal_amount"].strip()),
            "higher_is_better": row["higher_is_better"].strip().lower() == "true",
        })
    return goals


def save_goals_csv(goals: list[dict]):
    """Write goals to goals.csv in the project root."""
    with open(GOALS_FILE, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["key", "name", "emoji", "goal_amount", "higher_is_better"])
        for g in goals:
            writer.writerow([
                g["key"],
                g["name"],
                g["emoji"],
                g["goal"],
                str(g["higher_is_better"]).lower(),
            ])


def fetch_goals(creds: dict) -> list[dict] | None:
    """Fetch goals from server. Does NOT save to disk."""
    import requests

    try:
        resp = requests.get(
            f"{creds['server_url']}/api/v1/goals",
            headers=_auth_headers(creds),
            timeout=10,
        )
        if resp.status_code == 200:
            goals_csv = resp.json()["goalsCsv"]
            return parse_goals_csv(goals_csv)
    except requests.RequestException as e:
        logger.warning("Failed to fetch goals: %s", e)
    return None


def generate_goals_csv(goals: list[dict]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["key", "name", "emoji", "goal_amount", "higher_is_better"])
    for g in goals:
        writer.writerow([
            g["key"], g["name"], g["emoji"],
            g["goal"], str(g["higher_is_better"]).lower(),
        ])
    return output.getvalue()


def push_goals(creds: dict, goals: list[dict]) -> bool:
    """Push local goals to server."""
    import requests

    try:
        resp = requests.post(
            f"{creds['server_url']}/api/v1/goals",
            headers=_auth_headers(creds),
            json={"goalsCsv": generate_goals_csv(goals)},
            timeout=10,
        )
        return resp.status_code == 200
    except requests.RequestException as e:
        logger.warning("Failed to push goals: %s", e)
        return False


# ── Data merge helpers ───────────────────────────────────────────────

def _is_seed_data(data: dict) -> bool:
    """Seed data: empty, or a single date with all counts == 0.

    Real user data has records across multiple dates or any count > 0.
    """
    if not data:
        return True
    if len(data) > 1:
        return False
    # Single date — check if all counts are 0
    for day_data in data.values():
        if any(count != 0 for count in day_data.values()):
            return False
    return True


def get_changed_records(last_synced_at: str | None, data: dict, timestamps: dict) -> list[dict]:
    """Get records that changed locally since last sync."""
    changed = []
    for ts_key, updated_at in timestamps.items():
        if last_synced_at and updated_at <= last_synced_at:
            continue
        parts = ts_key.split(":", 1)
        if len(parts) != 2:
            continue
        date_str, habit_key = parts
        if date_str in data and habit_key in data[date_str]:
            changed.append({
                "date": date_str,
                "habit_key": habit_key,
                "count": data[date_str][habit_key],
                "updated_at": updated_at,
            })
    return changed


def merge_server_records(data: dict, timestamps: dict, records: list[dict]) -> bool:
    """Merge server records into local data + timestamps. Returns True if any data changed."""
    changed = False
    for record in records:
        date = record["date"]
        habit_key = record["habitKey"]
        count = record["count"]
        updated_at = record["updatedAt"]
        ts_key = f"{date}:{habit_key}"

        local_updated = timestamps.get(ts_key)
        if local_updated and local_updated >= updated_at:
            continue  # local is newer or equal

        if date not in data:
            data[date] = {}
        data[date][habit_key] = count
        timestamps[ts_key] = updated_at
        changed = True
    return changed


# ── Sync operations ─────────────────────────────────────────────────

def poll_today_data(creds: dict, data: dict, timestamps: dict, today_data_url: str) -> dict | None:
    """
    Poll via presigned S3 URL (no auth needed).
    Returns result dict or None on failure (expired URL / network error).
    """
    import requests

    try:
        resp = requests.get(today_data_url, timeout=10)
    except requests.RequestException:
        return None

    if resp.status_code == 403:
        return None  # presigned URL expired
    if resp.status_code != 200:
        return None

    body = resp.json()
    data_changed = merge_server_records(data, timestamps, body.get("dailyRecords", []))

    result = {
        "data_changed": data_changed,
        "goals_changed": False,
        "new_goals": None,
        "sync_state_updates": {"last_synced_at": body.get("syncedAt")},
        "error": None,
    }

    # Check if goals changed
    state = load_sync_state()
    server_goals_changed = body.get("goalsChangedAt")
    if server_goals_changed and server_goals_changed != state.get("goals_changed_at"):
        new_goals = fetch_goals(creds)
        if new_goals:
            result["goals_changed"] = True
            result["new_goals"] = new_goals
            result["sync_state_updates"]["goals_changed_at"] = server_goals_changed

    return result


def full_sync(creds: dict, data: dict, timestamps: dict) -> dict | None:
    """
    Full authenticated bidirectional sync.
    Returns result dict or None on network failure.
    """
    import requests

    state = load_sync_state()
    last_synced_at = state.get("last_synced_at")

    # First sync with real local data: stamp all unstamped records so they
    # get sent to the server and win via last-write-wins.  This prevents a
    # long-time local user's data from being overwritten by empty online data.
    # Seed data (single date, all zeros) is left unstamped so the server wins
    # — a fresh install shouldn't overwrite real online data.
    if last_synced_at is None and not _is_seed_data(data):
        stamp = now_iso()
        for date_str, day_data in data.items():
            for habit_key in day_data:
                ts_key = f"{date_str}:{habit_key}"
                if ts_key not in timestamps:
                    timestamps[ts_key] = stamp

    changed_records = get_changed_records(last_synced_at, data, timestamps)

    payload = {
        "lastSyncedAt": last_synced_at,
        "dailyRecords": [
            {
                "date": r["date"],
                "habitKey": r["habit_key"],
                "count": r["count"],
                "updatedAt": r["updated_at"],
            }
            for r in changed_records
        ],
    }

    try:
        resp = requests.post(
            f"{creds['server_url']}/api/v1/sync/daily_data",
            headers=_auth_headers(creds),
            json=payload,
            timeout=15,
        )
    except requests.RequestException as e:
        logger.warning("Sync request failed: %s", e)
        return None

    if resp.status_code == 200:
        body = resp.json()
        data_changed = merge_server_records(data, timestamps, body.get("dailyRecords", []))

        result = {
            "data_changed": data_changed,
            "goals_changed": False,
            "new_goals": None,
            "sync_state_updates": {
                "last_synced_at": body["syncedAt"],
                "today_data_url": body.get("todayDataUrl"),
            },
            "error": None,
        }

        server_goals_changed = body.get("goalsChangedAt")
        if server_goals_changed and server_goals_changed != state.get("goals_changed_at"):
            new_goals = fetch_goals(creds)
            if new_goals:
                result["goals_changed"] = True
                result["new_goals"] = new_goals
                result["sync_state_updates"]["goals_changed_at"] = server_goals_changed

        return result

    elif resp.status_code in (401, 402):
        return {
            "data_changed": False,
            "goals_changed": False,
            "new_goals": None,
            "sync_state_updates": {},
            "error": resp.status_code,
        }
    else:
        logger.warning("Sync returned status %d: %s", resp.status_code, resp.text)
        return None


def perform_sync(creds: dict, data: dict, timestamps: dict) -> dict | None:
    """
    Main sync entry point. Tries presigned-URL poll first if no local changes,
    falls back to full sync.
    """
    state = load_sync_state()
    last_synced_at = state.get("last_synced_at")
    today_data_url = state.get("today_data_url")

    # Check if we have local changes
    has_local_changes = False
    if last_synced_at:
        for updated_at in timestamps.values():
            if updated_at > last_synced_at:
                has_local_changes = True
                break
    else:
        has_local_changes = True  # first sync

    if not has_local_changes and today_data_url:
        result = poll_today_data(creds, data, timestamps, today_data_url)
        if result is not None:
            state.update({k: v for k, v in result["sync_state_updates"].items() if v is not None})
            save_sync_state(state)
            return result
        # poll failed — fall through to full sync

    result = full_sync(creds, data, timestamps)
    if result is not None and result.get("error") is None:
        state.update({k: v for k, v in result["sync_state_updates"].items() if v is not None})
        save_sync_state(state)
    return result


# ── SyncManager (background orchestrator) ────────────────────────────

class SyncManager:
    """Manages background sync with debouncing and periodic polling."""

    POLL_INTERVAL = 300   # 5 minutes
    DEBOUNCE_DELAY = 7    # seconds after last change

    def __init__(self, overlay):
        self.overlay = overlay
        self.creds = load_credentials()
        self.timestamps = load_timestamps()
        self._sync_lock = threading.Lock()
        self._debounce_timer: threading.Timer | None = None
        self._poll_timer: threading.Timer | None = None
        self._stopped = False

    @property
    def enabled(self) -> bool:
        return self.creds is not None

    def start(self):
        """Initial full sync + start periodic polling."""
        if not self.enabled:
            logger.info("No credentials found, sync disabled")
            return
        logger.info("Sync enabled for %s", self.creds["email"])
        threading.Thread(target=self._do_sync, daemon=True).start()
        self._schedule_poll()

    def stop(self):
        self._stopped = True
        if self._debounce_timer:
            self._debounce_timer.cancel()
        if self._poll_timer:
            self._poll_timer.cancel()

    def notify_change(self, date: str, habit_key: str):
        """Called when user modifies a habit. Records timestamp and schedules debounced sync."""
        if not self.enabled:
            return
        record_change(self.timestamps, date, habit_key)
        save_timestamps(self.timestamps)
        # Debounce: restart timer on each change
        if self._debounce_timer:
            self._debounce_timer.cancel()
        self._debounce_timer = threading.Timer(self.DEBOUNCE_DELAY, self._do_sync)
        self._debounce_timer.daemon = True
        self._debounce_timer.start()

    def sync_now(self):
        """Manual sync (always full sync)."""
        if not self.enabled:
            return
        threading.Thread(target=self._do_full_sync, daemon=True).start()

    def push_local_goals(self):
        """Push current local goals to the server in a background thread."""
        if not self.enabled:
            return
        def _push():
            ok = push_goals(self.creds, self.overlay.habits)
            logger.info("Push local goals: %s", "ok" if ok else "failed")
        threading.Thread(target=_push, daemon=True).start()

    def _schedule_poll(self):
        if self._stopped:
            return
        self._poll_timer = threading.Timer(self.POLL_INTERVAL, self._do_poll_cycle)
        self._poll_timer.daemon = True
        self._poll_timer.start()

    def _do_poll_cycle(self):
        if self._stopped:
            return
        self._do_sync()
        self._schedule_poll()

    def _do_full_sync(self):
        """Force a full sync (bypasses poll path). Always checks goals."""
        if not self._sync_lock.acquire(blocking=False):
            logger.debug("Sync already in progress, skipping")
            return
        try:
            logger.info("Starting full sync...")
            result = full_sync(self.creds, self.overlay.data, self.timestamps)
            logger.info("Full sync result: error=%s data_changed=%s goals_changed=%s",
                        result.get("error") if result else "no response",
                        result.get("data_changed") if result else None,
                        result.get("goals_changed") if result else None)
            if result is not None and result.get("error") is None:
                state = load_sync_state()
                state.update({k: v for k, v in result["sync_state_updates"].items() if v is not None})
                save_sync_state(state)
                # Manual sync: always fetch goals and compare
                if not result.get("goals_changed"):
                    server_goals = fetch_goals(self.creds)
                    if server_goals:
                        local_keys = {h["key"] for h in self.overlay.habits}
                        server_keys = {g["key"] for g in server_goals}
                        if local_keys != server_keys:
                            result["goals_changed"] = True
                            result["new_goals"] = server_goals
            save_timestamps(self.timestamps)
            self._handle_result(result)
        except Exception:
            logger.exception("Full sync crashed")
        finally:
            self._sync_lock.release()

    def _do_sync(self):
        if not self._sync_lock.acquire(blocking=False):
            logger.debug("Sync already in progress, skipping")
            return
        try:
            logger.info("Starting sync...")
            result = perform_sync(self.creds, self.overlay.data, self.timestamps)
            logger.info("Sync result: error=%s data_changed=%s goals_changed=%s",
                        result.get("error") if result else "no response",
                        result.get("data_changed") if result else None,
                        result.get("goals_changed") if result else None)
            save_timestamps(self.timestamps)
            self._handle_result(result)
        except Exception:
            logger.exception("Sync crashed")
        finally:
            self._sync_lock.release()

    def _handle_result(self, result: dict | None):
        """Process sync result — dispatch UI updates to the main thread."""
        if result is None:
            return

        error = result.get("error")
        if error == 401:
            self.overlay.root.after(
                0, self.overlay._show_sync_error,
                "Sync credentials invalid.\nPlease download new credentials\nfrom kutimo.app",
            )
            self.creds = None
            return
        elif error == 402:
            self.overlay.root.after(
                0, self.overlay._show_sync_error,
                "Subscription required for sync.",
            )
            self.creds = None
            return

        if result.get("goals_changed") and result.get("new_goals"):
            server_goals = result["new_goals"]
            local_keys = {h["key"] for h in self.overlay.habits}
            server_keys = {g["key"] for g in server_goals}
            if local_keys != server_keys:
                # Keys differ — ask the user
                self.overlay.root.after(0, self.overlay._prompt_goal_change, server_goals)
            else:
                # Same keys, just metadata changes — apply silently
                save_goals_csv(server_goals)
                self.overlay.root.after(0, self.overlay._reload_goals, server_goals)
        elif result.get("data_changed"):
            # Only data changed — refresh counts
            from .data import save_data
            save_data(self.overlay.data)
            self.overlay.root.after(0, self.overlay._refresh_display)
