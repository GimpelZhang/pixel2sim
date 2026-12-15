#!/usr/bin/env python3
"""Claude Code SessionStart hook: restore watchdog + ledger context.

After a resume or compaction the session must know, without being told again,
whether a child process is still running, whether the supervisor died, and
which plan tasks are still open.  Prints a short plain-text block on stdout,
which Claude Code injects into the session context.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

TASK_RE = re.compile(r"^\s*-\s*\[(?P<mark>[ xX])\]\s*(?P<id>(?:P|T|W)\d+)\b")

REPO_ROOT = Path(__file__).resolve().parents[2]
JOBS_DIR = Path(os.environ.get("P2S_JOBS_DIR", str(REPO_ROOT / "runs" / "watchdog")))
STATE_FILE = Path(os.environ.get("P2S_STATE_FILE", str(REPO_ROOT / ".omc" / "p2s" / "session_state.json")))
TERMINAL_WINDOW_S = 24 * 3600  # show only recent terminal jobs; older ones are noise
TERMINAL_LIMIT = 10


def discover_ledger() -> Path:
    """The active phase ledger: ``$P2S_LEDGER`` or the highest-phase ledger.

    Phase 4 must not depend on a hard-coded phase-3 path: each executor session
    creates ``~/robot/pixel2sim_phase<N>_Complete.md`` and the hooks follow it.
    """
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


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pid_alive(pid) -> bool:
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


def main() -> int:
    lines: list[str] = []
    state = str((read_json(STATE_FILE) or {}).get("state") or "idle")
    lines.append(f"[P2S watchdog] session_state={state}")

    if JOBS_DIR.is_dir():
        import time as _time
        terminal: list[tuple[float, str]] = []
        for entry in sorted(JOBS_DIR.iterdir()):
            st = read_json(entry / "status.json")
            if not st:
                continue
            st_state = st.get("state")
            if st_state == "running":
                if not pid_alive(st.get("watchdog_pid")):
                    st_state = "ORPHANED (watchdog dead, child pid=" + str(st.get("pid")) + ")"
                    lines.append(f"[P2S watchdog] ALERT job {st.get('name')}: {st_state}; "
                                 f"log={st.get('log')}")
                else:
                    lines.append(f"[P2S watchdog] job {st.get('name')}: running pid={st.get('pid')} "
                                 f"idle={st.get('idle_s')}s log={st.get('log')}")
            elif st_state in ("failed", "timeout", "stalled", "killed", "error"):
                try:
                    age = _time.time() - (entry / "status.json").stat().st_mtime
                except OSError:
                    age = 0.0
                if age <= TERMINAL_WINDOW_S:
                    terminal.append((age, f"[P2S watchdog] job {st.get('name')}: {st_state} "
                                          f"exit={st.get('exit_code')} reason={st.get('reason')} "
                                          f"log={st.get('log')}"))
        terminal.sort()
        lines.extend(text for _, text in terminal[:TERMINAL_LIMIT])

    ledger = discover_ledger()
    try:
        text = ledger.read_text(encoding="utf-8")
        pending = []
        done = 0
        for line in text.splitlines():
            m = TASK_RE.match(line)
            if not m:
                continue
            if m.group("mark") == " ":
                pending.append(m.group("id"))
            else:
                done += 1
        lines.append(f"[P2S ledger] {done} done, {len(pending)} pending"
                     + (f": {', '.join(pending[:12])}" if pending else ""))
    except OSError:
        lines.append(f"[P2S ledger] missing: {ledger}")

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
