"""Where everything lives. Paths are relative to the repository root unless noted."""

import os

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # absolute path of token-accounting/
REPO_ROOT = os.path.dirname(HOME)

FOLDER = "token-accounting"
LEDGER_PATH = f"{FOLDER}/records/token-ledger.jsonl"
SESSION_PARTS_PATH = f"{FOLDER}/records/session-parts.jsonl"
POLICY_PATH =f"{FOLDER}/policy.json"
CLI_PATH = f"{FOLDER}/bin/tokenledger"
