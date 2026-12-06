"""Tests for the session-process watchdog (stdlib unittest; pytest-compatible)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
WATCHDOG = TOOLS / "watchdog.py"
GUARD = TOOLS / "stop_guard.py"


def run_cli(tmp_dir: Path, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(WATCHDOG), "--dir", str(tmp_dir), *args],
        capture_output=True, text=True, timeout=timeout,
    )


def status_of(tmp_dir: Path, name: str) -> dict:
    return json.loads((tmp_dir / name / "status.json").read_text(encoding="utf-8"))


class WatchdogRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_success_records_status_and_log(self) -> None:
        proc = run_cli(self.tmp, "run", "--name", "ok", "--timeout", "20",
                       "--stall-timeout", "20", "--", sys.executable, "-c",
                       "print('hello-watchdog')")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        st = status_of(self.tmp, "ok")
        self.assertEqual(st["state"], "succeeded")
        self.assertEqual(st["exit_code"], 0)
        self.assertIn("hello-watchdog", st["log_tail"])
        self.assertTrue(Path(st["log"]).read_text(encoding="utf-8").find("hello-watchdog") >= 0)

    def test_failure_propagates_exit_code(self) -> None:
        proc = run_cli(self.tmp, "run", "--name", "bad", "--timeout", "20",
                       "--stall-timeout", "20", "--", sys.executable, "-c",
                       "import sys; sys.exit(3)")
        self.assertEqual(proc.returncode, 3)
        st = status_of(self.tmp, "bad")
        self.assertEqual(st["state"], "failed")
        self.assertEqual(st["exit_code"], 3)

    def test_total_timeout_kills_process_group(self) -> None:
        started = time.monotonic()
        proc = run_cli(self.tmp, "run", "--name", "slow", "--timeout", "1.5",
                       "--stall-timeout", "0", "--poll", "0.2", "--", sys.executable, "-c",
                       "import time; time.sleep(60)")
        elapsed = time.monotonic() - started
        self.assertEqual(proc.returncode, 124, proc.stdout + proc.stderr)
        self.assertLess(elapsed, 25, "timeout path should be prompt")
        st = status_of(self.tmp, "slow")
        self.assertEqual(st["state"], "timeout")
        pid = st.get("pid")
        if pid:
            time.sleep(0.2)
            self.assertFalse(Path(f"/proc/{pid}").exists() and
                             Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z")

    def test_stall_timeout_fires_without_output(self) -> None:
        proc = run_cli(self.tmp, "run", "--name", "silent", "--timeout", "90",
                       "--stall-timeout", "1", "--poll", "0.2", "--", sys.executable, "-c",
                       "import time; time.sleep(60)")
        self.assertEqual(proc.returncode, 125, proc.stdout + proc.stderr)
        self.assertEqual(status_of(self.tmp, "silent")["state"], "stalled")

    def test_child_heartbeat_prevents_stall(self) -> None:
        script = ("import pathlib,sys,time\n"
                  "hb=pathlib.Path(sys.argv[1])\n"
                  "for _ in range(8):\n"
                  "    hb.write_text('x')\n"
                  "    time.sleep(0.3)\n")
        proc = run_cli(self.tmp, "run", "--name", "hb", "--timeout", "30",
                       "--stall-timeout", "1.2", "--poll", "0.2",
                       "--heartbeat-file", str(self.tmp / "hb.file"),
                       "--", sys.executable, "-c", script, str(self.tmp / "hb.file"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(status_of(self.tmp, "hb")["state"], "succeeded")

    def test_grandchild_is_killed_on_timeout(self) -> None:
        pid_file = self.tmp / "grandchild.pid"
        script = f"sleep 60 & echo $! > {pid_file}; wait"
        proc = run_cli(self.tmp, "run", "--name", "tree", "--timeout", "1.5",
                       "--stall-timeout", "0", "--poll", "0.2", "--", "bash", "-c", script)
        self.assertEqual(proc.returncode, 124, proc.stdout + proc.stderr)
        for _ in range(50):
            if pid_file.exists() and pid_file.read_text().strip():
                break
            time.sleep(0.1)
        gpid = int(pid_file.read_text().strip())
        time.sleep(0.5)
        alive = Path(f"/proc/{gpid}").exists() and \
            Path(f"/proc/{gpid}/stat").read_text().split()[2] != "Z"
        self.assertFalse(alive, f"grandchild {gpid} survived watchdog timeout")

    def test_retries_until_success(self) -> None:
        marker = self.tmp / "attempt.marker"
        script = (f"if [ -f {marker} ]; then echo second-ok; exit 0; "
                  f"else touch {marker}; echo first-fail; exit 7; fi")
        proc = run_cli(self.tmp, "run", "--name", "retry", "--timeout", "30",
                       "--stall-timeout", "30", "--retries", "2", "--retry-delay", "0.1",
                       "--", "bash", "-c", script)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        st = status_of(self.tmp, "retry")
        self.assertEqual(st["state"], "succeeded")
        self.assertEqual(st["attempts"], 2)

    def test_status_reports_running_failed_and_orphan(self) -> None:
        # failed job
        run_cli(self.tmp, "run", "--name", "f", "--timeout", "20", "--stall-timeout", "20",
                "--", sys.executable, "-c", "raise SystemExit(9)")
        # fake running job supervised by this live test process
        d = self.tmp / "live"
        d.mkdir()
        (d / "status.json").write_text(json.dumps({
            "name": "live", "state": "running", "pid": os.getpid(),
            "watchdog_pid": os.getpid(), "poll_s": 1, "log": str(d / "log.txt"),
            "idle_s": 0, "exit_code": None,
        }))
        # fake orphan: watchdog dead, child alive
        d = self.tmp / "orphan"
        d.mkdir()
        (d / "status.json").write_text(json.dumps({
            "name": "orphan", "state": "running", "pid": os.getpid(),
            "watchdog_pid": 999999, "poll_s": 1, "log": str(d / "log.txt"),
            "idle_s": 0, "exit_code": None,
        }))
        proc = run_cli(self.tmp, "status")
        self.assertEqual(proc.returncode, 4, proc.stdout)
        self.assertIn("JOB orphan state=orphaned", proc.stdout)
        self.assertIn("JOB live state=running", proc.stdout)
        self.assertIn("JOB f state=failed", proc.stdout)

        proc = run_cli(self.tmp, "status", "--json")
        payload = json.loads(proc.stdout)
        names = {j["name"]: j["effective_state"] for j in payload["jobs"]}
        self.assertEqual(names["orphan"], "orphaned")
        self.assertEqual(names["live"], "running")


class StopGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.jobs = self.root / "jobs"
        self.jobs.mkdir()
        self.state = self.root / "state.json"
        self.ledger = self.root / "ledger.md"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def guard(self, payload: dict) -> subprocess.CompletedProcess:
        env = dict(os.environ,
                   P2S_JOBS_DIR=str(self.jobs),
                   P2S_STATE_FILE=str(self.state),
                   P2S_LEDGER=str(self.ledger))
        return subprocess.run([sys.executable, str(GUARD)],
                              input=json.dumps(payload), capture_output=True,
                              text=True, env=env, timeout=20)

    def write_ledger(self, pending: bool) -> None:
        mark = " " if pending else "x"
        self.ledger.write_text(f"- [{mark}] T0 env\n- [x] T1 data\n", encoding="utf-8")

    def write_job(self, name: str, child_alive: bool, watchdog_alive: bool) -> None:
        d = self.jobs / name
        d.mkdir()
        (d / "status.json").write_text(json.dumps({
            "name": name, "state": "running",
            "pid": os.getpid() if child_alive else 999998,
            "watchdog_pid": os.getpid() if watchdog_alive else 999999,
            "poll_s": 1, "log": str(d / "log.txt"), "idle_s": 0,
        }), encoding="utf-8")

    def test_stop_hook_active_allows(self) -> None:
        self.write_ledger(pending=True)
        self.state.write_text('{"state": "working"}')
        out = self.guard({"stop_hook_active": True})
        self.assertEqual(out.stdout.strip(), "")

    def test_decision_point_allows(self) -> None:
        self.write_ledger(pending=True)
        self.state.write_text('{"state": "decision_point"}')
        out = self.guard({})
        self.assertEqual(out.stdout.strip(), "")

    def test_pending_ledger_blocks_in_working(self) -> None:
        self.write_ledger(pending=True)
        self.state.write_text('{"state": "working"}')
        out = self.guard({})
        payload = json.loads(out.stdout)
        self.assertEqual(payload["decision"], "block")
        self.assertIn("T0", payload["reason"])

    def test_all_tasks_done_allows(self) -> None:
        self.write_ledger(pending=False)
        self.state.write_text('{"state": "working"}')
        out = self.guard({})
        self.assertEqual(out.stdout.strip(), "")

    def test_running_job_blocks_even_when_idle(self) -> None:
        self.write_ledger(pending=False)
        self.state.write_text('{"state": "idle"}')
        self.write_job("build", child_alive=True, watchdog_alive=True)
        payload = json.loads(self.guard({}).stdout)
        self.assertEqual(payload["decision"], "block")
        self.assertIn("build", payload["reason"])

    def test_orphan_job_blocks_with_alert(self) -> None:
        self.write_ledger(pending=False)
        self.state.write_text('{"state": "idle"}')
        self.write_job("lost", child_alive=True, watchdog_alive=False)
        payload = json.loads(self.guard({}).stdout)
        self.assertIn("ORPHANED", payload["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
