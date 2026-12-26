#!/usr/bin/env python3
"""Session-process watchdog for long-horizon work.

Purpose: no long-running child (build, download, Blender job, sweep) may hang or
die without this session finding out.  Every child runs under this wrapper,
which

  * starts the child in its own process group so the whole tree can be killed,
  * records a machine-readable status file (state / pid / idle time / exit code),
  * enforces a total timeout and an output-silence ("stall") timeout,
  * refuses to leave orphaned process groups behind,
  * prints a final one-line verdict, so a background shell notification wakes
    the session even when the child is silent.

Companion pieces:
  * `stop_guard.py`   - Claude Code Stop hook: blocks a stop while jobs are
                        running or while the ledger still has pending tasks.
  * `session_start.py` - Claude Code SessionStart hook: prints job + ledger
                        state after a resume/compaction.

Only the Python standard library is used, and this file lives outside the
`p2s` package so it also runs on the host Python (3.10) before the conda env
`p2s` exists.

Usage
-----
    watchdog.py run --name pip-install [--timeout 3600] [--stall-timeout 900] \
        [--retries 2] [--cwd DIR] [--env K=V] -- pip install -e .
    watchdog.py status [--json]
    watchdog.py watch [--jobs a,b] [--poll 5] [--exit-when-idle]
    watchdog.py kill --job NAME
    watchdog.py state --set working|decision_point|done [--note TEXT]

Exit codes of `run`: 0 succeeded, child exit code if it failed, 124 timeout,
125 stalled, 130 interrupted/killed.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_POLL_S = 2.0
DEFAULT_TIMEOUT_S = 3600.0
DEFAULT_STALL_TIMEOUT_S = 1800.0
KILL_GRACE_S = 10.0

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JOBS_DIR = REPO_ROOT / "runs" / "watchdog"
DEFAULT_STATE_FILE = REPO_ROOT / ".omc" / "p2s" / "session_state.json"

TERMINAL_STATES = {"succeeded", "failed", "timeout", "stalled", "killed", "error"}


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def _now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _pid_alive(pid: int | None) -> bool:
    """True if pid exists and is not a zombie."""
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    stat = Path(f"/proc/{int(pid)}/stat")
    try:
        fields = stat.read_text(encoding="utf-8").split()
        return len(fields) > 2 and fields[2] != "Z"
    except OSError:
        return True


def _job_name_ok(name: str) -> bool:
    return bool(name) and "/" not in name and "\\" not in name and name not in (".", "..")


def _tail(path: Path, limit: int = 2000) -> str:
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - limit))
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


def _file_mtime(path: Path | None) -> float | None:
    if path is None:
        return None
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _cleanup_containers(job: str) -> None:
    """Remove docker containers labelled for this job.

    ``docker run`` containers live in the daemon, so killing the docker CLI
    process group does not stop them.  tools/run.sh labels its container with
    ``p2s.watchdog.job=<job>``; this is the backstop for a SIGKILLed client.
    """
    try:
        listed = subprocess.run(
            ["docker", "ps", "-q", "--filter", f"label=p2s.watchdog.job={job}"],
            capture_output=True, text=True, timeout=15)
        ids = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        if ids:
            subprocess.run(["docker", "rm", "-f", *ids], capture_output=True,
                           text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


# --------------------------------------------------------------------------
# job store
# --------------------------------------------------------------------------

class JobStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def job_dir(self, name: str) -> Path:
        return self.root / name

    def status_path(self, name: str) -> Path:
        return self.job_dir(name) / "status.json"

    def list_statuses(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not self.root.is_dir():
            return out
        for entry in sorted(self.root.iterdir()):
            if not entry.is_dir():
                continue
            status = _read_json(entry / "status.json")
            if status is None:
                continue
            status["_dir"] = str(entry)
            status["_status_mtime_age_s"] = round(time.time() - (entry / "status.json").stat().st_mtime, 1)
            status["_watchdog_alive"] = _pid_alive(status.get("watchdog_pid"))
            status["_child_alive"] = _pid_alive(status.get("pid"))
            out.append(status)
        out.sort(key=lambda s: s.get("started_ts") or 0)
        return out


def effective_state(status: dict[str, Any]) -> str:
    """Stored state, corrected when the watchdog itself died or hung."""
    state = str(status.get("state") or "unknown")
    if state != "running":
        return state
    if not status.get("_watchdog_alive"):
        return "orphaned" if status.get("_child_alive") else "dead"
    # The watchdog rewrites status.json every poll; a very old status file means
    # the watchdog is frozen even though its process still exists.
    if (status.get("_status_mtime_age_s") or 0) > max(120.0, 6 * float(status.get("poll_s") or 2.0)):
        return "hung"
    return "running"


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------

class _StopRequested(Exception):
    pass


def _install_signal_handlers() -> None:
    def handler(signum, _frame):
        raise _StopRequested(f"signal {signum}")

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(sig, handler)
        except (OSError, ValueError):
            pass


def _spawn(cmd: list[str], cwd: str | None, env: dict[str, str], log_path: Path) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as log_fh:
        return subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # own process group: killpg reaches grandchildren
            close_fds=True,
        )


def _kill_group(pid: int, sig: int) -> None:
    try:
        os.killpg(os.getpgid(pid), sig)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def _terminate(proc: subprocess.Popen, grace_s: float = KILL_GRACE_S) -> None:
    if proc.poll() is None:
        _kill_group(proc.pid, signal.SIGTERM)
        deadline = time.monotonic() + grace_s
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(0.2)
    # Whatever is left in the group dies hard; no orphans.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


def cmd_run(args: argparse.Namespace) -> int:
    if not _job_name_ok(args.name):
        print(f"watchdog: invalid job name {args.name!r}", file=sys.stderr)
        return 2
    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print("watchdog: no command given (use `-- cmd ...`)", file=sys.stderr)
        return 2

    _install_signal_handlers()
    store = JobStore(args.dir)
    job_dir = store.job_dir(args.name)
    status_path = store.status_path(args.name)

    existing = _read_json(status_path)
    if existing and effective_state({**existing, "_watchdog_alive": _pid_alive(existing.get("watchdog_pid")),
                                     "_child_alive": _pid_alive(existing.get("pid")),
                                     "_status_mtime_age_s": 0.0}) == "running":
        print(f"watchdog: job {args.name!r} is already running (pid {existing.get('pid')})", file=sys.stderr)
        return 2
    # Only clean up labelled containers once we own the job dir (never before
    # the duplicate-start guard: that would kill a live sibling job).
    _cleanup_containers(args.name)

    job_dir.mkdir(parents=True, exist_ok=True)
    log_path = job_dir / "log.txt"
    heartbeat_path = job_dir / "heartbeat"
    if log_path.exists():
        log_path.unlink()
    log_path.touch()

    env = dict(os.environ)
    env["P2S_WATCHDOG_JOB"] = args.name
    for item in args.env or []:
        key, sep, value = item.partition("=")
        if not sep:
            print(f"watchdog: --env expects K=V, got {item!r}", file=sys.stderr)
            return 2
        env[key] = value

    child_hb = Path(args.heartbeat_file).expanduser() if args.heartbeat_file else None
    started_ts = time.time()
    started_mono = time.monotonic()

    def base_status() -> dict[str, Any]:
        return {
            "name": args.name,
            "cmd": cmd,
            "cwd": args.cwd or os.getcwd(),
            "log": str(log_path),
            "watchdog_pid": os.getpid(),
            "timeout_s": args.timeout,
            "stall_timeout_s": args.stall_timeout,
            "poll_s": args.poll,
            "started_at": _now_iso(),
            "started_ts": started_ts,
        }

    def write_status(state: str, **extra: Any) -> None:
        payload = base_status()
        idle_ref = max(filter(None, [
            _file_mtime(log_path),
            _file_mtime(child_hb),
        ]), default=None)
        payload.update({
            "state": state,
            "updated_at": _now_iso(),
            "elapsed_s": round(time.monotonic() - started_mono, 1),
            "idle_s": round(time.time() - idle_ref, 1) if idle_ref else None,
            "log_bytes": log_path.stat().st_size if log_path.exists() else 0,
            "log_tail": _tail(log_path),
        })
        payload.update(extra)
        _write_json_atomic(status_path, payload)

    attempt = 0
    proc: subprocess.Popen | None = None
    state = "error"
    reason = ""
    while True:
        attempt += 1
        write_status("running", attempt=attempt)
        try:
            proc = _spawn(cmd, args.cwd, env, log_path)
        except OSError as exc:
            state, reason = "error", f"spawn failed: {exc}"
            break
        write_status("running", attempt=attempt, pid=proc.pid, pgid=proc.pid)

        try:
            while True:
                rc = proc.poll()
                if rc is not None:
                    if rc == 0:
                        state, reason = "succeeded", "exit 0"
                    else:
                        state, reason = "failed", f"exit {rc}"
                    break
                now = time.monotonic()
                elapsed = now - started_mono
                if args.timeout and elapsed > args.timeout:
                    reason = f"total timeout {args.timeout:g}s exceeded (attempt {attempt})"
                    _terminate(proc)
                    state = "timeout"
                    break
                if args.stall_timeout:
                    idle_ref = max(filter(None, [_file_mtime(log_path), _file_mtime(child_hb)]),
                                   default=started_ts)
                    idle = time.time() - idle_ref
                    if idle > args.stall_timeout:
                        reason = f"no output for {idle:.0f}s (stall timeout {args.stall_timeout:g}s, attempt {attempt})"
                        _terminate(proc)
                        state = "stalled"
                        break
                heartbeat_path.touch()
                write_status("running", attempt=attempt, pid=proc.pid, pgid=proc.pid)
                time.sleep(args.poll)
        except _StopRequested as exc:
            reason = f"watchdog interrupted ({exc})"
            if proc.poll() is None:
                _terminate(proc)
            _cleanup_containers(args.name)
            state = "killed"
            break
        finally:
            if proc.poll() is None:
                _terminate(proc)

        if state in ("succeeded", "killed") or attempt > args.retries:
            break
        delay = args.retry_delay * attempt
        print(f"watchdog: job {args.name} attempt {attempt} {state} ({reason}); "
              f"retrying in {delay:.0f}s", flush=True)
        write_status("retrying", attempt=attempt, last_state=state, last_reason=reason)
        try:
            time.sleep(delay)
        except _StopRequested:
            state, reason = "killed", "interrupted during retry backoff"
            break

    exit_code = proc.returncode if proc is not None else None
    write_status(
        state,
        pid=proc.pid if proc is not None else None,
        pgid=proc.pid if proc is not None else None,
        exit_code=exit_code,
        reason=reason,
        attempts=attempt,
        finished_at=_now_iso(),
        duration_s=round(time.monotonic() - started_mono, 1),
    )
    print(f"WATCHDOG_JOB {args.name} {state} exit={exit_code} "
          f"duration={round(time.monotonic() - started_mono, 1)}s log={log_path}", flush=True)

    if state == "succeeded":
        return 0
    if state == "timeout":
        return 124
    if state == "stalled":
        return 125
    if state == "killed":
        return 130
    return exit_code if isinstance(exit_code, int) and exit_code != 0 else 1


# --------------------------------------------------------------------------
# status
# --------------------------------------------------------------------------

def cmd_status(args: argparse.Namespace) -> int:
    store = JobStore(args.dir)
    rows = store.list_statuses()
    if args.job:
        rows = [r for r in rows if r.get("name") == args.job]

    summary: dict[str, int] = {}
    for row in rows:
        state = effective_state(row)
        summary[state] = summary.get(state, 0) + 1

    if args.json:
        print(json.dumps({"jobs": [{**{k: v for k, v in r.items() if not k.startswith("_")},
                                    "effective_state": effective_state(r)} for r in rows],
                          "summary": summary}, indent=2))
    else:
        for row in rows:
            state = effective_state(row)
            extra = ""
            if state == "orphaned":
                extra = "  <-- CHILD ALIVE, WATCHDOG DEAD: investigate/kill"
            elif state in ("hung", "dead"):
                extra = "  <-- WATCHDOG GONE/FROZEN: investigate"
            print(f"JOB {row.get('name')} state={state} pid={row.get('pid')} "
                  f"wd={row.get('watchdog_pid')} elapsed={row.get('elapsed_s')}s "
                  f"idle={row.get('idle_s')}s exit={row.get('exit_code')}{extra}")
        print("WATCHDOG_STATUS " + " ".join(f"{k}={v}" for k, v in sorted(summary.items())))

    if any(effective_state(r) in ("orphaned", "hung") for r in rows):
        return 4
    if any(effective_state(r) == "running" for r in rows):
        return 3
    if any(effective_state(r) not in ("succeeded", "unknown") for r in rows):
        return 5
    return 0


# --------------------------------------------------------------------------
# watch
# --------------------------------------------------------------------------

def cmd_watch(args: argparse.Namespace) -> int:
    store = JobStore(args.dir)
    wanted = set(filter(None, (s.strip() for s in (args.jobs or "").split(","))))
    last: dict[str, str] = {}
    warned_orphan: set[str] = set()
    deadline = time.monotonic() + args.timeout if args.timeout else None
    while True:
        rows = [r for r in store.list_statuses() if not wanted or r.get("name") in wanted]
        for row in rows:
            name = str(row.get("name"))
            state = effective_state(row)
            if last.get(name) != state:
                last[name] = state
                print(f"WATCHDOG_JOB {name} {state} pid={row.get('pid')} "
                      f"exit={row.get('exit_code')} idle={row.get('idle_s')}s", flush=True)
            if state in ("orphaned", "hung", "dead") and name not in warned_orphan:
                warned_orphan.add(name)
                print(f"WATCHDOG_ALERT {name} {state} pid={row.get('pid')} "
                      f"wd={row.get('watchdog_pid')} log={row.get('log')}", flush=True)
        if args.exit_when_idle and rows and all(effective_state(r) in TERMINAL_STATES for r in rows):
            print(f"WATCHDOG_ALL_TERMINAL n={len(rows)}", flush=True)
            return 0
        if deadline is not None and time.monotonic() > deadline:
            print(f"WATCHDOG_WATCH_TIMEOUT n={len(rows)}", flush=True)
            return 0
        time.sleep(args.poll)


# --------------------------------------------------------------------------
# kill
# --------------------------------------------------------------------------

def cmd_kill(args: argparse.Namespace) -> int:
    store = JobStore(args.dir)
    status = _read_json(store.status_path(args.job))
    if status is None:
        print(f"watchdog: unknown job {args.job!r}", file=sys.stderr)
        return 2
    state = effective_state({**status, "_watchdog_alive": _pid_alive(status.get("watchdog_pid")),
                             "_child_alive": _pid_alive(status.get("pid")),
                             "_status_mtime_age_s": 0.0})
    killed = []
    for key in ("pid", "watchdog_pid"):
        pid = status.get(key)
        if _pid_alive(pid):
            _kill_group(int(pid), signal.SIGKILL)
            killed.append(f"{key}={pid}")
    status.update({"state": "killed", "reason": f"killed externally by CLI (was {state})",
                   "finished_at": _now_iso(), "exit_code": None})
    status.pop("_dir", None)
    _write_json_atomic(store.status_path(args.job), status)
    _cleanup_containers(args.job)
    print(f"WATCHDOG_KILLED {args.job} {','.join(killed) or 'nothing-alive'}")
    return 0


# --------------------------------------------------------------------------
# session state (used by the Stop guard)
# --------------------------------------------------------------------------

def cmd_state(args: argparse.Namespace) -> int:
    path = Path(args.file).expanduser()
    if args.set:
        if args.set not in ("working", "decision_point", "done", "idle"):
            print("watchdog: state must be working|decision_point|done|idle", file=sys.stderr)
            return 2
        _write_json_atomic(path, {"state": args.set, "note": args.note or "",
                                  "updated_at": _now_iso()})
        print(f"WATCHDOG_STATE {args.set}")
    else:
        print(json.dumps(_read_json(path) or {"state": "idle"}, indent=2))
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Session-process watchdog")
    p.add_argument("--dir", default=str(DEFAULT_JOBS_DIR), help="job state directory")
    sub = p.add_subparsers(dest="sub", required=True)

    r = sub.add_parser("run", help="run a command under supervision")
    r.add_argument("--name", required=True)
    r.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)
    r.add_argument("--stall-timeout", type=float, default=DEFAULT_STALL_TIMEOUT_S,
                   help="kill after this many seconds without log/heartbeat progress (0 disables)")
    r.add_argument("--poll", type=float, default=DEFAULT_POLL_S)
    r.add_argument("--cwd", default=None)
    r.add_argument("--env", action="append", metavar="K=V")
    r.add_argument("--heartbeat-file", default=None,
                   help="optional child-written progress file counted as activity")
    r.add_argument("--retries", type=int, default=0)
    r.add_argument("--retry-delay", type=float, default=5.0)
    r.add_argument("cmd", nargs=argparse.REMAINDER)

    s = sub.add_parser("status", help="show job states")
    s.add_argument("--job", default=None)
    s.add_argument("--json", action="store_true")

    w = sub.add_parser("watch", help="stream state transitions (for Monitor)")
    w.add_argument("--jobs", default=None, help="comma-separated names")
    w.add_argument("--poll", type=float, default=5.0)
    w.add_argument("--exit-when-idle", action="store_true")
    w.add_argument("--timeout", type=float, default=0.0)

    k = sub.add_parser("kill", help="kill a job and its process group")
    k.add_argument("--job", required=True)

    st = sub.add_parser("state", help="get/set the session guard state")
    st.add_argument("--set", default=None)
    st.add_argument("--note", default="")
    st.add_argument("--file", default=str(DEFAULT_STATE_FILE))
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.sub == "run":
        return cmd_run(args)
    if args.sub == "status":
        return cmd_status(args)
    if args.sub == "watch":
        return cmd_watch(args)
    if args.sub == "kill":
        return cmd_kill(args)
    if args.sub == "state":
        return cmd_state(args)
    raise AssertionError(args.sub)


if __name__ == "__main__":
    sys.exit(main())
