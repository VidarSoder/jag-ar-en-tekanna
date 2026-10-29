import io
import json
import os
import shutil
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

from timelog import cli


class TimelogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        for name, value in {"LOG_PATH": os.path.join(self.tmp, "time-log.jsonl"),
                            "STATE_DIR": os.path.join(self.tmp, ".state"),
                            "ACTIVITY_PATH": os.path.join(self.tmp, ".state", "current-activity")}.items():
            patcher = mock.patch.object(cli, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)

    def run_cli(self, *args, stdin=None):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("sys.stdin", io.StringIO(stdin or "")):
            code = cli.main(list(args))
        return code, out.getvalue()

    def test_run_logs_wall_time_and_exit_code(self):
        code, _ = self.run_cli("run", "--activity", "a: b", "--", "sh", "-c", "sleep 0.2; exit 3")
        self.assertEqual(code, 3)
        [e] = cli.entries()
        self.assertEqual((e["kind"], e["activity"], e["exit_code"]), ("run", "a: b", 3))
        self.assertGreaterEqual(e["seconds"], 0.2)

    def test_turn_hooks_use_current_activity_and_ignore_mid_turn_prompts(self):
        self.run_cli("activity", "mug: phase 0")
        payload = json.dumps({"session_id": "s1"})
        self.run_cli("hook", "turn-start", stdin=payload)
        with open(cli.turn_path("s1")) as f:
            first = f.read()
        self.run_cli("hook", "turn-start", stdin=payload)  # a message typed mid-turn
        with open(cli.turn_path("s1")) as f:
            self.assertEqual(f.read(), first)
        self.run_cli("hook", "turn-end", stdin=payload)
        [e] = cli.entries()
        self.assertEqual((e["kind"], e["activity"], e["session_id"]), ("agent-turn", "mug: phase 0", "s1"))

    def test_sessions_keep_their_own_activity(self):
        self.run_cli("activity", "mug: shared")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "kb"
        self.run_cli("activity", "keyboard: gold")
        del os.environ["CLAUDE_CODE_SESSION_ID"]
        for session in ("kb", "mug"):
            payload = json.dumps({"session_id": session})
            self.run_cli("hook", "turn-start", stdin=payload)
            self.run_cli("hook", "turn-end", stdin=payload)
        self.assertEqual({e["session_id"]: e["activity"] for e in cli.entries()}, {"kb": "keyboard: gold", "mug": "mug: shared"})
        os.environ["CLAUDE_CODE_SESSION_ID"] = "kb"
        self.run_cli("run", "--", "true")
        self.assertEqual(cli.entries()[-1]["activity"], "keyboard: gold")

    def test_turn_end_without_start_uses_the_prompt_time_from_the_transcript(self):
        transcript = os.path.join(self.tmp, "t.jsonl")
        started = time.time() - 30
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(started))
        with open(transcript, "w") as f:
            f.write(json.dumps({"type": "user", "uuid": "u1", "timestamp": stamp, "message": {"content": "hi"}}) + "\n")
        self.run_cli("hook", "turn-end", stdin=json.dumps({"session_id": "s2", "transcript_path": transcript}))
        [e] = cli.entries()
        self.assertAlmostEqual(e["seconds"], 30, delta=2)
        self.run_cli("hook", "turn-end", stdin=json.dumps({"session_id": "s2", "transcript_path": transcript}))
        self.assertEqual(len(cli.entries()), 1)  # the same turn is not logged twice

    def test_transcript_turns_split_on_prompts_not_tool_results(self):
        path = os.path.join(self.tmp, "t.jsonl")
        rows = [("user", "a", "2026-01-01T10:00:00.000Z", "start"),
                ("assistant", "b", "2026-01-01T10:00:05.000Z", None),
                ("user", "c", "2026-01-01T10:00:09.000Z", [{"type": "tool_result"}]),
                ("assistant", "d", "2026-01-01T10:00:20.000Z", None),
                ("user", "e", "2026-01-01T10:05:00.000Z", "next"),
                ("assistant", "f", "2026-01-01T10:05:30.000Z", None)]
        with open(path, "w") as f:
            for t, u, ts, content in rows:
                f.write(json.dumps({"type": t, "uuid": u, "timestamp": ts, "message": {"content": content}}) + "\n")
        turns, last = cli.transcript_turns(path)
        self.assertEqual([(u, round(e - s)) for u, s, e in turns], [("a", 20)])
        self.assertEqual((last[0], round(last[2] - last[1])), ("e", 30))

    def test_report_totals(self):
        self.run_cli("add", "--activity", "x", "--minutes", "2")
        self.run_cli("add", "--activity", "y", "--minutes", "1")
        _, out = self.run_cli("report", "--format", "json")
        self.assertEqual({r["group"][0]: r["seconds"] for r in json.loads(out)}, {"x": 120, "y": 60})


if __name__ == "__main__":
    unittest.main()
