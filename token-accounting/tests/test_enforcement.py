import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tokenledger.cli import REPO_ROOT
from tokenledger.enforcement import agent_guard, commit_rules
from tokenledger.ledger import Ledger, parse
from tokenledger.enforcement.commit_rules import verify_history
from tokenledger.sources import claude_code

SETUP = ["token-accounting/bin", "token-accounting/tokenledger", "token-accounting/policy.json",
         "token-accounting/README.md", ".githooks", ".claude/settings.json", ".gitattributes"]
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo)
        for path in SETUP:
            src, dst = os.path.join(REPO_ROOT, path), os.path.join(self.repo, path)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isdir(src):
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy(src, dst)
        self.git("init", "-q", "-b", "main")
        self.tl("install", "--quiet")
        self.record("first", 10)
        self.git("add", "-A")
        self.git("commit", "-qm", "setup")

    def git(self, *args):
        return subprocess.run(["git", "-C", self.repo, *args], env=ENV, check=True, capture_output=True, text=True)

    def git_unhooked(self, *args):
        return self.git("-c", "core.hooksPath=/dev/null", *args)

    def tl(self, *args):
        return subprocess.run(["python3", os.path.join(self.repo, "token-accounting", "bin", "tokenledger"), *args],
                              env=ENV, check=True, capture_output=True, text=True)

    def record(self, key, output):
        self.tl("record", "--provider", "openai", "--model", "gpt-5", "--key", key, "--output", str(output))

    def problems(self):
        return verify_history(self.repo)[0]

    def add_file(self, name, folder="token-accounting"):
        path = os.path.join(folder, name)
        with open(os.path.join(self.repo, path), "w") as f:
            f.write(name)
        self.git("add", path)

    def test_structure_rule_blocks_files_at_root_and_unreadable_folders(self):
        for name, folder in [("stray.py", ""), ("README.md", "My_Part")]:
            os.makedirs(os.path.join(self.repo, folder), exist_ok=True)
            self.add_file(name, folder)
            with self.assertRaises(subprocess.CalledProcessError) as err:
                self.git("commit", "-qm", "x")
            self.assertIn("structure:", err.exception.stderr)
            self.git("rm", "-q", "--cached", os.path.join(folder, name))
        os.makedirs(os.path.join(self.repo, "billing"))
        self.add_file("README.md", "billing")
        self.git("commit", "-qm", "billing part")

    def test_hooked_commits_pass_and_carry_trailers(self):
        self.record("second", 5)
        self.add_file("a.txt")
        self.git("commit", "-qm", "a")
        self.assertEqual(self.problems(), [])
        msg = self.git("log", "-1", "--format=%B").stdout
        self.assertIn("Token-Ledger-Entries: 3", msg)
        self.assertIn("Token-Usage: openai/gpt-5 requests=2 input=0 output=15", msg)

    def test_commit_without_hooks_fails_trailer_rule(self):
        self.add_file("a.txt")
        self.git_unhooked("commit", "-qm", "a")
        self.assertTrue(any("(C5)" in p for p in self.problems()), self.problems())

    def test_amend_recomputes_trailers(self):
        self.add_file("a.txt")
        self.git("commit", "-qm", "a")
        self.record("late", 1)
        self.git("commit", "-q", "--amend", "--no-edit")
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.git("log", "-1", "--format=%B").stdout.count("Token-Ledger-Head"), 1)

    def test_removing_policy_or_setup_fails(self):
        self.git("rm", "-q", ".githooks/commit-msg")
        self.git_unhooked("commit", "-qm", "drop hook")
        self.assertTrue(any("(C2)" in p for p in self.problems()))
        self.git("rm", "-q", "token-accounting/policy.json")
        self.git_unhooked("commit", "-qm", "drop policy")
        self.assertTrue(any("(C1)" in p for p in self.problems()))

    def test_rewritten_ledger_fails_append_only_rule(self):
        path = os.path.join(self.repo, "token-accounting", "records", "token-ledger.jsonl")
        with open(path) as f:
            lines = f.readlines()
        with open(path, "w") as f:
            f.writelines(lines[:1])  # still a valid chain, but the recorded request is gone
        self.git("add", "-A")
        self.git_unhooked("commit", "-qm", "shrink")
        self.assertTrue(any("(C4)" in p for p in self.problems()), self.problems())

    def test_merge_of_a_side_that_alone_changed_the_ledger_stays_append_only(self):
        # main records m1; feature records f1, then merges main (its order: f1, m1).
        self.git("checkout", "-qb", "feature")
        self.git("checkout", "-q", "main")
        self.record("m1", 3)
        self.add_file("m.txt")
        self.git("commit", "-qm", "m1")
        self.git("checkout", "-q", "feature")
        self.record("f1", 4)
        self.add_file("f.txt")
        self.git("commit", "-qm", "f1")
        self.git("merge", "-q", "--no-edit", "main")
        # main moves on without touching the ledger, so git takes feature's ledger as it is.
        self.git("checkout", "-q", "main")
        self.add_file("n.txt")
        self.git("commit", "-qm", "n")
        main_ledger = self.git("show", "HEAD:token-accounting/records/token-ledger.jsonl").stdout
        with self.assertRaises(subprocess.CalledProcessError) as err:
            self.git("merge", "-q", "--no-edit", "feature")
        self.assertIn("git commit --no-edit", err.exception.stderr)
        self.git("commit", "-q", "--no-edit")
        merged = self.git("show", "HEAD:token-accounting/records/token-ledger.jsonl").stdout
        self.assertTrue(merged.startswith(main_ledger))
        self.assertIn('"key":"f1"', merged)
        self.assertEqual(self.problems(), [])

    def test_merge_whose_hooks_record_new_usage_stops_so_the_commit_carries_it(self):
        # git merge commits the tree it built before pre-merge-commit ran, but commit-msg reads the index after it:
        # usage the hook's sync stages would miss the merge commit while its trailers count it (C5; f0d047cf).
        self.git("checkout", "-qb", "feature")
        self.record("f1", 4)
        self.add_file("f.txt")
        self.git("commit", "-qm", "f1")
        self.git("checkout", "-q", "main")
        self.record("m1", 3)
        self.add_file("m.txt")
        self.git("commit", "-qm", "m1")
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home)
        # the hooks run in the work tree as git resolves it (/private/var/..., not /var/...)
        transcripts = os.path.join(home, ".claude", "projects", claude_code.encode_project_path(os.path.realpath(self.repo)))
        os.makedirs(transcripts)
        with open(os.path.join(transcripts, "s.jsonl"), "w") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": "2026-11-16T18:49:06Z", "sessionId": "s",
                                "requestId": "req_late", "message": {"id": "msg_late", "model": "claude-opus-5-5",
                                "usage": {"input_tokens": 1, "output_tokens": 2}}}) + "\n")
        env = {**ENV, "HOME": home}
        git = lambda *a: subprocess.run(["git", "-C", self.repo, *a], env=env, check=True, capture_output=True, text=True)
        with self.assertRaises(subprocess.CalledProcessError) as err:
            git("merge", "-q", "--no-edit", "feature")
        self.assertIn("git commit --no-edit", err.exception.stderr)
        git("commit", "-q", "--no-edit")
        merged = self.git("show", "HEAD:token-accounting/records/token-ledger.jsonl").stdout
        self.assertIn('"key":"anthropic:msg_late"', merged)
        self.assertEqual(self.problems(), [])

    def test_a_named_c5_exception_passes_only_trailers_its_child_carries(self):
        # X's trailers count request b, which X's ledger lacks and its child Y carries (as f0d047cf and ac06dbc895).
        self.record("b", 2)
        ledger = os.path.join(self.repo, "token-accounting", "records", "token-ledger.jsonl")
        with open(ledger, "rb") as f:
            entries = parse(f.read())
        self.add_file("x.txt")
        msg = "x\n\n" + "\n".join(commit_rules.expected_trailers(entries)) + "\n"
        self.git_unhooked("commit", "-q", "-m", msg)                 # stages only x.txt: the ledger without b
        x = self.git("rev-parse", "HEAD").stdout.strip()
        self.add_file("y.txt")
        self.git("commit", "-qm", "y")                               # its hooks stage the ledger with b
        c5 = lambda: [p for p in self.problems() if "(C5)" in p]
        self.assertEqual(len(c5()), 1)
        with mock.patch.dict(commit_rules.C5_EXCEPTIONS, {x: (entries[-1]["hash"], "test")}):
            self.assertEqual(self.problems(), [])
        with mock.patch.dict(commit_rules.C5_EXCEPTIONS, {x: (entries[-2]["hash"], "test")}):
            self.assertEqual(len(c5()), 1)                           # a head the trailers do not name

    def test_a_named_untrailered_commit_passes_only_while_its_ledger_is_its_parents(self):
        # X has no Token-* trailers (made where commit-msg did not run, as 836ba55) and records no usage.
        self.add_file("x.txt")
        self.git_unhooked("commit", "-q", "-m", "x")
        x = self.git("rev-parse", "HEAD").stdout.strip()
        c5 = lambda: [p for p in self.problems() if "(C5)" in p]
        self.assertEqual(len(c5()), 1)
        with mock.patch.dict(commit_rules.C5_UNTRAILERED, {x: "test"}):
            self.assertEqual(self.problems(), [])
        # Z has no trailers either but its ledger grew: named or not, it fails.
        self.record("c", 3)
        self.git("add", "-A")
        self.git_unhooked("commit", "-q", "-m", "z")
        z = self.git("rev-parse", "HEAD").stdout.strip()
        with mock.patch.dict(commit_rules.C5_UNTRAILERED, {x: "test", z: "test"}):
            self.assertEqual([p[:10] for p in c5()], [z[:10]])

    def test_commits_before_policy_are_not_held_to_it(self):
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo)
        subprocess.run(["git", "-C", repo, "init", "-q"], env=ENV, check=True)
        subprocess.run(["git", "-C", repo, "commit", "-q", "--allow-empty", "-m", "old"], env=ENV, check=True)
        self.assertEqual(verify_history(repo), ([], 0))

    def test_sharded_ledger_preserves_chain_and_passes_history_rules(self):
        # Record a few entries, then split the active ledger into sealed shard(s) + active tail
        # and keep appending through the normal hooks: C1-C5 must all pass seamlessly.
        self.record("s1", 7)
        self.record("s2", 8)
        self.add_file("b.txt")
        self.git("commit", "-qm", "before shard")
        ledger_path = os.path.join(self.repo, "token-accounting", "records", "token-ledger.jsonl")
        with open(ledger_path, "rb") as f:
            before = f.read()
        led = Ledger(ledger_path, max_shard_bytes=500)
        created = led.roll_if_needed()
        self.assertTrue(len(created) >= 1, "expected at least one sealed shard")
        self.assertEqual(led.raw_bytes(), before)
        self.record("s3", 9)
        self.add_file("c.txt")
        self.git("commit", "-qm", "after shard")
        self.assertEqual(self.problems(), [])
        msg = self.git("log", "-1", "--format=%B").stdout
        self.assertIn("Token-Ledger-Entries: 5", msg)
        self.assertIn("Token-Usage: openai/gpt-5 requests=4 input=0 output=34", msg)

    def roll(self):
        path = os.path.join(self.repo, "token-accounting", "records", "token-ledger.jsonl")
        self.assertTrue(Ledger(path, max_shard_bytes=500).roll_if_needed())

    def commit(self, name, key):
        self.record(key, 4)
        self.add_file(name + ".txt")
        self.git("commit", "-qm", name)

    def keys(self, rev="HEAD"):
        return [e["key"].split(":")[-1] for e in parse(commit_rules.find_ledger(self.repo, rev))[1:]]

    def merge(self, branch):
        """Merge through the normal hooks; they may stop it to have `git commit` finish it with a rebuilt ledger."""
        ours = commit_rules.find_ledger(self.repo, "HEAD")
        sealed = commit_rules.find_ledger(self.repo, "HEAD", sealed_only=True)
        self.git("merge", "-q", "--no-edit", branch)
        self.assertTrue(commit_rules.find_ledger(self.repo, "HEAD").startswith(ours))
        self.assertEqual(commit_rules.find_ledger(self.repo, "HEAD", sealed_only=True), sealed)
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.git("status", "--short", "--untracked-files=all", "--", "token-accounting/records").stdout, "")

    def test_branches_with_the_same_sealed_shards_merge_into_one_valid_chain(self):
        self.record("s1", 7)
        self.roll()
        self.commit("sharded", "s2")
        self.git("checkout", "-qb", "feature")
        self.commit("f", "f1")
        self.git("checkout", "-q", "main")
        self.commit("m", "m1")
        self.merge("feature")
        self.assertEqual(self.keys(), ["first", "s1", "s2", "m1", "f1"])

    def test_a_branch_from_before_the_shards_merges_into_the_sharded_ledger(self):
        self.git("checkout", "-qb", "feature")
        self.commit("f", "f1")
        self.git("checkout", "-q", "main")
        self.record("m1", 3)
        self.roll()
        self.commit("sharded", "m2")
        self.merge("feature")
        self.assertEqual(self.keys(), ["first", "m1", "m2", "f1"])

    def test_a_side_with_other_sealed_shards_stops_the_merge_and_changes_nothing(self):
        self.record("s1", 7)
        self.roll()
        self.commit("sharded", "s2")
        self.git("checkout", "-qb", "feature")
        self.record("f1", 4)
        self.roll()  # feature alone seals one more shard
        self.commit("f", "f2")
        self.git("checkout", "-q", "main")
        self.commit("m", "m1")
        head, ours = self.git("rev-parse", "HEAD").stdout, commit_rules.find_ledger(self.repo, "HEAD")
        with self.assertRaises(subprocess.CalledProcessError) as err:
            self.git("merge", "-q", "--no-edit", "feature")
        self.assertIn("does not continue the sealed shards", err.exception.stderr)
        self.git("merge", "--abort")
        self.assertEqual((self.git("rev-parse", "HEAD").stdout, commit_rules.find_ledger(self.repo, "HEAD")), (head, ours))
        self.assertEqual(self.problems(), [])


class GuardTests(unittest.TestCase):
    def blocked(self, tool, **inp):
        return agent_guard.check({"tool_name": tool, "tool_input": inp}) is not None

    def test_blocks_bypasses(self):
        for cmd in ["git commit --no-verify -m x", "git commit -nm x", "git -C . commit -an -m x",
                    "git config core.hooksPath /dev/null", "git -c core.hooksPath=/dev/null commit -m x",
                    "git push --force origin main", "git push -f", "git push origin +main",
                    "git rebase main", "git cherry-pick abc", "git pull --rebase", "git filter-branch",
                    "echo '{}' >> audit/token-ledger.jsonl", "sed -i '' 's/1/2/' audit/token-ledger.jsonl",
                    "git checkout HEAD~1 -- audit/token-ledger.jsonl", "rm audit/token-ledger.jsonl",
                    "cat x | tee audit/token-ledger.jsonl"]:
            self.assertTrue(self.blocked("Bash", command=cmd), cmd)
        self.assertTrue(self.blocked("Write", file_path="/r/audit/token-ledger.jsonl"))
        self.assertTrue(self.blocked("Edit", file_path="audit/token-ledger.jsonl"))
        self.assertTrue(self.blocked("Edit", file_path="token-accounting/records/token-ledger-001.jsonl"))
        self.assertTrue(self.blocked("Bash", command="rm token-accounting/records/token-ledger-001.jsonl"))

    def test_allows_normal_work(self):
        for cmd in ["git commit -m 'add feature'", "git commit -am 're-enable the -x flag'", "git push origin main",
                    "git config --get core.hooksPath", "git merge feature", "git commit --amend --no-edit",
                    "cat audit/token-ledger.jsonl", "jq -c . audit/token-ledger.jsonl 2>/dev/null",
                    "token-accounting/bin/tokenledger report", "git mv audit/token-ledger.jsonl records/", "git log -p audit/token-ledger.jsonl", "git pull --rebase=false"]:
            self.assertFalse(self.blocked("Bash", command=cmd), cmd)
        self.assertFalse(self.blocked("Edit", file_path="/r/tokenledger/cli.py"))

    def test_gt_in_quoted_text_or_heredoc_body_is_not_a_redirect(self):
        ledger = "token-accounting/records/token-ledger.jsonl"
        for cmd in [f'git add {ledger} && git commit -m "x" -m "Co-Authored-By: C <noreply@example.com>"',
                    f"git add {ledger} && git commit -m 'a -> b'",
                    f"git add {ledger} && git commit -F - <<'EOF'\nCo-Authored-By: C <noreply@example.com>\nEOF",
                    f'git add {ledger} && git commit -m "it\'s \\"quoted\\" > not a redirect"']:
            self.assertFalse(self.blocked("Bash", command=cmd), cmd)

    def test_real_redirects_around_quotes_and_in_nested_shells_still_blocked(self):
        ledger = "token-accounting/records/token-ledger.jsonl"
        for cmd in [f'echo x > "{ledger}"', f"echo '>' >> {ledger}",
                    f"cat <<'EOF' > {ledger}\nx\nEOF",
                    f'bash -c "echo x > {ledger}"', f"sh -c 'printf x >> {ledger}'",
                    f'eval "echo x > {ledger}"', f'git commit -m "{ledger}" && python3 -c "open(1)"']:
            self.assertTrue(self.blocked("Bash", command=cmd), cmd)


if __name__ == "__main__":
    unittest.main()
