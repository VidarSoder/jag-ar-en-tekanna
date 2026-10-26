"""Where the time goes: one log of agent turns, timed runs (training, renders, evals) and manual entries.

The log is `time-tracking/records/time-log.jsonl`, one JSON object per line, appended only:

    {"kind": "agent-turn" | "run" | "manual", "activity": "...", "started_at": "...Z",
     "ended_at": "...Z", "seconds": 12.3, ...details}

`activity` is free text, by convention "<part>: <what>", e.g. "mug-from-photo: training v1".
The current activity (set with `timelog activity ...`) labels agent turns and runs that
don't name their own.
"""
