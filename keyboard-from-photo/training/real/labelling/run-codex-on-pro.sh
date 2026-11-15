#!/bin/bash
# The careful labeller through Codex CLI on the owner's ChatGPT plan (pro-labeller-codex.md, then pro-labeller.md), on
# the MacBook Pro while run-on-pro.sh (Claude Code) waits out its account's usage limit: one batch of 12 photos a run,
# again and again, each run's tokens recorded in the ledger from Codex's own session file (record-codex-usage.py).
# The owner (2026-11-15): "the mb pro does have a chatgpt one as well that can be used, preferably a better model, just
# a plus account so will also run out quite a lot though, but that's fine".
#
# Two labellers never review at once (photo-review.py next hands both the same photos): a batch starts only while no
# Claude batch runs, and none after UNTIL ("YYYY-MM-DD HH:MM", the Claude limit's reset less a batch), when this ends
# and run-on-pro.sh carries on alone. The plan's own limit is waited out (30 min at a time). Codex keeps its login in
# ~/.codex/auth.json, so this can be started over ssh:
#   cd ~/Desktop/develop/jag-ar-en-tekanna && SANDBOX=off UNTIL="2026-11-16 18:15" nohup caffeinate -i \
#     keyboard-from-photo/training/real/labelling/run-codex-on-pro.sh > /dev/null 2>&1 < /dev/null &
# MODEL (default gpt-6-astra, the plan's strongest) and EFFORT (high) pick the model; it stops on PAUSE or DONE like
# run-on-pro.sh, and after 6 failures in a row that are not the plan's limit.
cd "$(dirname "$0")/../../../.." || exit 1
D=keyboard-from-photo/training/data/real-review
L=keyboard-from-photo/training/real/labelling
CODEX=${CODEX:-/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex}
MODEL=${MODEL:-gpt-6-astra}; EFFORT=${EFFORT:-high}; UNTIL=${UNTIL:-}
PIDS=/tmp/kb-codex-labeller.pid
log() { echo "$(date '+%m-%d %H:%M') $*" >> $D/codex-runner.log; }
if [ -f $PIDS ] && kill -0 "$(cat $PIDS)" 2>/dev/null; then echo "a Codex runner is going already ($(cat $PIDS))"; exit 1; fi
echo $$ > $PIDS
mkdir -p $D/codex-streams
prompt=$(mktemp); cat $L/pro-labeller-codex.md $L/pro-labeller.md > "$prompt"   # on stdin: no process shows the brief
log "runner $$ starts ($MODEL, effort $EFFORT${UNTIL:+, until $UNTIL})"
fails=0
while [ ! -f $D/PAUSE ] && [ ! -f $D/DONE ]; do
  if [ -n "$UNTIL" ] && [[ "$(date '+%Y-%m-%d %H:%M')" > "$UNTIL" ]]; then log "past $UNTIL: ends (run-on-pro.sh goes on)"; break; fi
  if pgrep -f "# The careful labeller|# This run is through Cursor" > /dev/null; then sleep 120; continue; fi   # a Claude or Cursor batch
  stream=$D/codex-streams/$(date +%m%d-%H%M%S).jsonl; out=$(mktemp)
  log "batch starts"
  # Codex's own sandbox: it writes only in this checkout (and the temp folders), with the network on for the brief's
  # text research; nothing asks for approval (nobody is there to give it). SAM 3 gets no Metal inside it (2026-11-15:
  # "No Metal device available"), so a run there stops without a record; SANDBOX=off, started by the owner, runs
  # Codex outside it, as run-on-pro.sh runs Claude Code with bypassPermissions
  if [ "${SANDBOX:-on}" = off ]; then how=(--dangerously-bypass-approvals-and-sandbox)
  else how=(-s workspace-write -c sandbox_workspace_write.network_access=true -c approval_policy='"never"'); fi
  "$CODEX" exec --json -m "$MODEL" -c model_reasoning_effort="\"$EFFORT\"" "${how[@]}" \
    -C "$PWD" - < "$prompt" > "$stream" 2> "$out"
  rc=$?
  /usr/bin/python3 $L/record-codex-usage.py "$stream" >> $D/codex-runner.log 2>> "$out"
  recorded=$?
  said=$( { grep -E '"type":"(error|turn\.failed)"' "$stream"; cat "$out"; } \
    | grep -oiE "usage limit[^\"]{0,120}|hit your [^\"]{0,120}|rate limit[^\"]{0,120}" | head -1)   # errors only, not the run's own text
  if [ $recorded -eq 4 ] || [ -n "$said" ]; then
    log "batch ended ($rc): the plan's limit${said:+: $said}; waiting 30 min"; rm -f "$out"; fails=0; sleep 1800; continue
  fi
  if [ $rc -ne 0 ] || [ $recorded -ne 0 ]; then
    fails=$((fails + 1)); log "batch failed (exit $rc, usage $recorded, $fails in a row): $(tail -3 "$out" | tr '\n' ' ' | cut -c1-300)"
    rm -f "$out"; [ $fails -ge 6 ] && { log "6 failures in a row: ends"; break; }
    sleep $((fails <= 3 ? 300 : 1800)); continue
  fi
  log "batch ended (0)"; rm -f "$out"; fails=0
done
rm -f "$prompt" $PIDS
