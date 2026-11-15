import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from tokenledger import providers, record_usage
from tokenledger.cli import cmd_merge_driver, main, updates_for
from tokenledger.ledger import Ledger, LedgerError, canonical, verify
from tokenledger.sources import claude_code


def assistant(msg_id, output, model="claude-opus-5-5", ts="2026-10-26T10:00:00Z", **extra):
    return {
        "type": "assistant", "timestamp": ts, "sessionId": "s1", "requestId": "req_" + msg_id,
        "message": {"id": msg_id, "model": model, "usage": {
            "input_tokens": 3, "output_tokens": output, "cache_creation_input_tokens": 100,
            "cache_read_input_tokens": 1000, "output_tokens_details": {"thinking_tokens": 5}}},
        **extra,
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.projects = os.path.join(self.tmp, "projects")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        self.pdir = os.path.join(self.projects, claude_code.encode_project_path(self.repo))
        os.makedirs(self.pdir)
        self.ledger_path = os.path.join(self.repo, "audit", "token-ledger.jsonl")
        self.ledger = Ledger(self.ledger_path)
        self._orig = claude_code.PROJECTS_DIR
        claude_code.PROJECTS_DIR = self.projects
        self.addCleanup(setattr, claude_code, "PROJECTS_DIR", self._orig)

    def write_transcript(self, name, records):
        path = os.path.join(self.pdir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")
        return path

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--repo", self.repo, "--ledger", self.ledger_path, *args])
        return code, out.getvalue() + err.getvalue()

    def tamper(self, index, fn):
        with open(self.ledger_path) as f:
            lines = f.readlines()
        e = json.loads(lines[index])
        fn(e)
        lines[index] = canonical(e) + "\n"
        with open(self.ledger_path, "w") as f:
            f.writelines(lines)


class TranscriptTests(Base):
    def test_streamed_chunks_count_once_with_final_usage(self):
        self.write_transcript("a.jsonl", [assistant("m1", 8), assistant("m1", 241), {"type": "user"}])
        found = claude_code.collect(claude_code.project_transcripts(self.repo, self.projects), self.projects)
        self.assertEqual(list(found), ["anthropic:m1"])
        self.assertEqual(found["anthropic:m1"]["tokens"],
                         {"input": 3, "output": 241, "cache_creation_input": 100, "cache_read_input": 1000, "reasoning": 5})
        self.assertEqual(found["anthropic:m1"]["evidence"]["line"], 2)

    def test_message_copied_into_resumed_session_counts_once(self):
        self.write_transcript("a.jsonl", [assistant("m1", 50)])
        self.write_transcript("b.jsonl", [assistant("m1", 50), assistant("m2", 10)])
        self.run_cli("sync")
        self.assertEqual(len(self.ledger.entries()), 3)  # genesis + m1 + m2

    def test_subagents_and_worktrees_included_unrelated_projects_not(self):
        self.write_transcript("s1/subagents/agent-x.jsonl", [assistant("sub", 7, model="claude-haiku-5-5", agentId="x", isSidechain=True)])
        wt = os.path.join(self.projects, claude_code.encode_project_path(self.repo) + "--claude-worktrees-feat")
        os.makedirs(wt)
        with open(os.path.join(wt, "w.jsonl"), "w") as f:
            f.write(json.dumps(assistant("wt", 1)) + "\n")
        other = os.path.join(self.projects, claude_code.encode_project_path(self.repo) + "2")
        os.makedirs(other)
        with open(os.path.join(other, "o.jsonl"), "w") as f:
            f.write(json.dumps(assistant("other", 1)) + "\n")
        self.run_cli("sync")
        keys = {e.get("key") for e in self.ledger.entries()}
        self.assertEqual(keys, {None, "anthropic:sub", "anthropic:wt"})
        sub = [e for e in self.ledger.entries() if e.get("key") == "anthropic:sub"][0]
        self.assertEqual(sub["model"], "claude-haiku-5-5")
        self.assertEqual(sub["source"]["agent_id"], "x")

    def test_synthetic_messages_are_not_api_usage(self):
        self.write_transcript("a.jsonl", [assistant("syn", 0, model="<synthetic>")])
        self.run_cli("sync")
        self.assertEqual(self.ledger.entries(), [])

    def test_sync_is_idempotent_and_amends_partial_counts(self):
        path = self.write_transcript("a.jsonl", [assistant("m1", 8)])
        self.run_cli("sync")
        self.run_cli("sync")
        self.assertEqual(len(self.ledger.entries()), 2)
        self.write_transcript("a.jsonl", [assistant("m1", 300)])
        _, out = self.run_cli("sync")
        self.assertIn("1 amendment", out)
        entries = self.ledger.entries()
        self.assertEqual((entries[2]["kind"], entries[2]["amends"], entries[2]["tokens"]["output"]), ("amend", 1, 300))
        code, out = self.run_cli("report", "--format", "json")
        self.assertEqual(json.loads(out)["total"]["output"], 300)
        self.assertEqual(json.loads(out)["total"]["requests"], 1)
        self.assertEqual(self.run_cli("verify", "--transcripts")[0], 0, path)


class IntegrityTests(Base):
    def setUp(self):
        super().setUp()
        self.write_transcript("a.jsonl", [assistant("m1", 10), assistant("m2", 20, ts="2026-10-26T11:00:00Z")])
        self.run_cli("sync")

    def test_clean_ledger_verifies(self):
        code, out = self.run_cli("verify", "--transcripts")
        self.assertEqual(code, 0, out)

    def test_edited_token_count_detected(self):
        self.tamper(1, lambda e: e["tokens"].update(output=1))
        code, out = self.run_cli("verify")
        self.assertEqual(code, 1)
        self.assertIn("hash mismatch", out)

    def test_rehashed_edit_still_detected_by_chain_and_raw_usage(self):
        from tokenledger.ledger import entry_hash

        def edit(e):
            e["tokens"]["output"] = 1
            e["hash"] = entry_hash(e)
        self.tamper(1, edit)
        _, out = self.run_cli("verify")
        self.assertIn("chain broken", out)
        self.assertIn("disagree with raw_usage", out)

    def test_deleted_entry_detected(self):
        with open(self.ledger_path) as f:
            lines = f.readlines()
        with open(self.ledger_path, "w") as f:
            f.writelines(lines[:1] + lines[2:])
        code, out = self.run_cli("verify")
        self.assertEqual(code, 1)
        self.assertIn("chain broken", out)

    def test_truncated_last_line_detected(self):
        with open(self.ledger_path, "a") as f:
            f.write('{"partial":')
        code, out = self.run_cli("verify")
        self.assertEqual(code, 1)

    def test_refuses_to_append_to_broken_ledger(self):
        self.tamper(1, lambda e: e["tokens"].update(output=1))
        self.write_transcript("a.jsonl", [assistant("m3", 1)])
        code, out = self.run_cli("sync")
        self.assertEqual(code, 1)
        self.assertIn("refusing to append", out)

    def test_transcript_cross_check_finds_unsynced_usage(self):
        self.write_transcript("a.jsonl", [assistant("m3", 1)])
        code, out = self.run_cli("verify", "--transcripts")
        self.assertEqual(code, 1)
        self.assertIn("not in ledger", out)


class OtherProviderTests(Base):
    def test_openai_usage_normalized(self):
        usage = {"prompt_tokens": 1000, "completion_tokens": 300,
                 "prompt_tokens_details": {"cached_tokens": 600}, "completion_tokens_details": {"reasoning_tokens": 200}}
        self.assertEqual(providers.openai(usage),
                         {"input": 400, "output": 300, "cache_creation_input": 0, "cache_read_input": 600, "reasoning": 200})
        responses_api = {"input_tokens": 50, "output_tokens": 9, "input_tokens_details": {"cached_tokens": 0}}
        self.assertEqual(providers.openai(responses_api)["input"], 50)

    def test_codex_usage_normalized(self):
        usage = {"input_tokens": 16253, "cached_input_tokens": 13184, "cache_write_input_tokens": 1000,
                 "output_tokens": 50, "reasoning_output_tokens": 20, "total_tokens": 16303}
        self.assertEqual(providers.codex(usage),
                         {"input": 2069, "output": 50, "cache_creation_input": 1000, "cache_read_input": 13184, "reasoning": 20})

    def test_record_cli_and_duplicate_key_refused(self):
        code, _ = self.run_cli("record", "--provider", "openai", "--model", "gpt-5", "--request-id", "r1",
                               "--usage-json", '{"prompt_tokens": 10, "completion_tokens": 2}')
        self.assertEqual(code, 0)
        code, out = self.run_cli("record", "--provider", "openai", "--model", "gpt-5", "--request-id", "r1", "--output", "5")
        self.assertEqual(code, 1)
        self.assertIn("already recorded", out)
        code, _ = self.run_cli("record", "--provider", "google", "--model", "gemini-x", "--input", "7", "--output", "3")
        self.assertEqual(code, 0)
        code, out = self.run_cli("report", "--format", "json")
        rows = {(r["provider"], r["model"]): r for r in json.loads(out)["rows"]}
        self.assertEqual(rows[("openai", "gpt-5")]["input"], 10)
        self.assertEqual(rows[("google", "gemini-x")]["total"], 10)
        self.assertEqual(self.run_cli("verify")[0], 0)

    def test_record_usage_api(self):
        tokens = record_usage("anthropic", "claude-sonnet-5-5", {"input_tokens": 4, "output_tokens": 2},
                              request_id="msg_x", ledger_path=self.ledger_path)
        self.assertEqual(tokens["output"], 2)
        with self.assertRaises(LedgerError):
            record_usage("anthropic", "claude-sonnet-5-5", {"input_tokens": 4}, request_id="msg_x", ledger_path=self.ledger_path)

    def test_report_by_part_counts_tagged_sessions_their_subagents_and_project_calls(self):
        # Usage recorded before the tag still counts towards the part: tags only group entries.
        self.write_transcript("kb.jsonl", [assistant("k1", 10, sessionId="kb")])
        self.write_transcript("kb/subagents/agent-a.jsonl", [assistant("k2", 20, sessionId="kb", isSidechain=True, agentId="a")])
        self.write_transcript("mug.jsonl", [assistant("m1", 40, sessionId="mug")])
        self.run_cli("sync")
        self.run_cli("record", "--provider", "openai", "--model", "gpt-5", "--key", "app1", "--output", "80", "--part", "keyboard")
        code, out = self.run_cli("tag", "keyboard", "--session", "kb")
        self.assertEqual(code, 0, out)
        code, out = self.run_cli("report", "--by", "part", "--format", "json")
        rows = {(r["part"], r["model"]): r["output"] for r in json.loads(out)["rows"]}
        self.assertEqual(rows, {("keyboard", "claude-opus-5-5"): 30, ("keyboard", "gpt-5"): 80, ("-", "claude-opus-5-5"): 40})
        code, out = self.run_cli("report", "--part", "-", "--format", "json")
        self.assertEqual(json.loads(out)["total"]["output"], 40)
        code, out = self.run_cli("verify")
        self.assertEqual(code, 0, out)


class MergeDriverTests(Base):
    def test_branches_merge_into_one_valid_chain(self):
        self.write_transcript("a.jsonl", [assistant("shared", 10)])
        self.run_cli("sync")
        theirs_path = os.path.join(self.tmp, "theirs.jsonl")
        shutil.copy(self.ledger_path, theirs_path)
        main(["--ledger", theirs_path, "record", "--provider", "openai", "--model", "gpt-5", "--key", "t1", "--output", "4"])
        main(["--ledger", self.ledger_path, "record", "--provider", "openai", "--model", "gpt-5", "--key", "o1", "--output", "1"])

        class Args:
            ours, theirs = self.ledger_path, theirs_path
        self.assertEqual(cmd_merge_driver(Args, None), 0)
        entries = self.ledger.entries()
        self.assertEqual(verify(entries), [])
        self.assertEqual([e.get("key") for e in entries], [None, "anthropic:shared", "o1", "t1"])
        self.assertEqual(entries[3]["merged_from"]["seq"], 2)


class UpdateRuleTests(unittest.TestCase):
    def test_smaller_count_in_a_copy_never_lowers_the_record(self):
        rec = {"key": "k", "tokens": {"output": 5}, "occurred_at": None}
        latest = {"k": {"seq": 1, "tokens": {"output": 9}}}
        self.assertEqual(updates_for({"k": rec}, latest), [])


if __name__ == "__main__":
    unittest.main()
