#!/usr/bin/env python3
"""Claude Code Stop-hook guard for the pixel2sim Phase 1 execution session.

Blocks a turn from ending when it is *not* a real decision point:

  * any watchdog job is still running (or its watchdog died -> orphaned), or
  * the session is marked ``working`` and the execution ledger still has
    unchecked tasks.

A stop is allowed when the session state is ``decision_point`` (we are asking
the user something) or ``done``.  ``stop_hook_active`` is honoured to avoid
self-reinforcing hook loops.

Contract (Claude Code hooks reference): read the hook payload JSON on stdin,
print ``{"decision": "block", "reason": "..."}`` on stdout to block, or print
nothing and exit 0 to allow.  Never crash the session: any internal error
fails open.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JOBS_DIR = REPO_ROOT / "runs" / "watchdog"
DEFAULT_STATE_FILE = REPO_ROOT / ".omc" / "p2s" / "session_state.json"


def discover_ledger() -> Path:
    """The active phase ledger: ``$P2S_LEDGER`` or the highest-phase ledger."""
    override = os.environ.get("P2S_LEDGER")
    if override:
        return Path(override).expanduser()
    root = Path.home() / "robot"
    best: tuple[int, Path] | None = None
    try:
        for path in root.glob("pixel2sim_phase*_Complete.md"):
            match = re.search(r"pixel2sim_phase(\d+)_Complete\.md$", path.name)
            if match:
                phase = int(match.group(1))
                if best is None or phase > best[0]:
                    best = (phase, path)
    except OSError:
        best = None
    return best[1] if best else root / "pixel2sim_phase4_Complete.md"

TASK_RE = re.compile(r"^\s*-\s*\[(?P<mark>[ xX])\]\s*(?P<id>(?:P|T|W)\d+)\b(?P<rest>.*)$")


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (PermissionError, ValueError, OSError):
        return True
    try:
        return Path(f"/proc/{int(pid)}/stat").read_text(encoding="utf-8").split()[2] != "Z"
    except OSError:
        return True


def pending_tasks(ledger: Path) -> list[str]:
    try:
        lines = ledger.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[str] = []
    for line in lines:
        m = TASK_RE.match(line)
        if m and m.group("mark") == " ":
            out.append(m.group("id"))
    return out


def bad_jobs(jobs_dir: Path) -> list[str]:
    """Jobs that are running or whose supervisor is gone/frozen."""
    out: list[str] = []
    if not jobs_dir.is_dir():
        return out
    now = __import__("time").time()
    for entry in sorted(jobs_dir.iterdir()):
        if not entry.is_dir():
            continue
        status_path = entry / "status.json"
        st = _read_json(status_path)
        if not st or st.get("state") != "running":
            continue
        try:
            age = now - status_path.stat().st_mtime
        except OSError:
            age = 1e9
        if not _pid_alive(st.get("watchdog_pid")):
            kind = "ORPHANED (child alive, watchdog dead)" if _pid_alive(st.get("pid")) else "DEAD"
        elif age > 120:
            kind = "HUNG (watchdog process frozen)"
        else:
            kind = f"running pid={st.get('pid')}"
        out.append(f"{st.get('name')}: {kind}, idle={st.get('idle_s')}s, log={st.get('log')}")
    return out


def main() -> int:
    payload = {}
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except (ValueError, OSError):
        payload = {}

    if payload.get("stop_hook_active"):
        return 0

    ledger = discover_ledger()
    jobs_dir = Path(os.environ.get("P2S_JOBS_DIR", str(DEFAULT_JOBS_DIR))).expanduser()
    state_file = Path(os.environ.get("P2S_STATE_FILE", str(DEFAULT_STATE_FILE))).expanduser()

    state = str((_read_json(state_file) or {}).get("state") or "idle")
    if state in ("decision_point", "done"):
        return 0

    reasons: list[str] = []
    jobs = bad_jobs(jobs_dir)
    if jobs:
        reasons.append("watchdog jobs active: " + "; ".join(jobs))

    if state == "working":
        pending = pending_tasks(ledger)
        if pending:
            reasons.append(f"{len(pending)} ledger tasks pending: {', '.join(pending[:12])} "
                           f"(ledger: {ledger})")

    if reasons:
        reason = ("P2S watchdog: non-decision-point stop blocked. " + " | ".join(reasons) +
                  " | Continue the work. If you genuinely need the user (CP1/CP2 or a blocking "
                  "question), run `python3 tools/watchdog/watchdog.py state --set decision_point` "
                  "first, then ask. Set `--set done` only when the whole phase is verified.")
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # fail open, but leave a trace
        try:
            err = REPO_ROOT / "runs" / "watchdog" / "stop_guard.err"
            err.parent.mkdir(parents=True, exist_ok=True)
            err.write_text(f"{exc!r}\n", encoding="utf-8")
        except OSError:
            pass
        sys.exit(0)
