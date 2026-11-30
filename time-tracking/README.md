# Time tracking

Where the time goes on this project: every Claude Code turn, every timed run
(training, rendering, evaluation), and anything logged by hand, in one log:
[`records/time-log.jsonl`](records/time-log.jsonl).

## Layout

```
time-tracking/
├── README.md
├── LICENSE                MIT, for the code (scope: the main README)
├── records/
│   ├── time-log.jsonl     one JSON entry per line, appended only
│   └── .state/            local only (gitignored): the current activity, open turns
├── bin/timelog            command-line entry point
├── timelog/cli.py         the commands and the Claude Code hooks
└── tests/
```

## What gets logged

| Kind | How | Detail |
|---|---|---|
| `agent-turn` | automatically: Claude Code hooks (`UserPromptSubmit` starts the clock, `Stop` stops it) | session id; labelled with the current activity |
| `run` | `timelog run -- <command>`, used for every training, render and eval run | the command, exit code; logged even if it fails or is interrupted |
| `manual` | `timelog add --activity … --minutes …` | a note |

Every entry has `activity`, `started_at`, `ended_at` (UTC) and `seconds`.
Activities are free text, by convention `<part>: <what>`, e.g.
`mug-from-photo: training v1`. Set inside a Claude Code session, the activity is that
session's own (`CLAUDE_CODE_SESSION_ID`), so sessions working on different parts at once
don't relabel each other's turns; elsewhere it is the shared one.

Turns before the hooks existed were recovered from the Claude Code transcripts
with `timelog backfill`, which skips turns already logged.

## Commands

```bash
time-tracking/bin/timelog activity "mug-from-photo: phase 1"   # label what comes next
time-tracking/bin/timelog run --activity "mug-from-photo: training v1" -- python3 train.py
time-tracking/bin/timelog report                               # time per activity, largest first
time-tracking/bin/timelog report --by day                      # or: kind, activity-kind; --format json
python3 -m unittest discover -s time-tracking/tests -t time-tracking
```

Training scripts also keep their own per-stage timings (data, epochs, export)
in their run manifest. The `run` entry here is the wall time of the whole run.
