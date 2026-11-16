#!/bin/bash
# The careful labeller through Codex CLI on the owner's ChatGPT plan (pro-labeller-codex.md, then pro-labeller.md), on
# the MacBook Pro: one batch of 12 photos a run, again and again, each run's tokens recorded in the ledger from Codex's
# own session file (record-codex-usage.py). The owner (2026-11-15): "the mb pro does have a chatgpt one as well that
# can be used, preferably a better model, just a plus account so will also run out quite a lot though, but that's
# fine"; then, the same evening, "make sure to just use the codex one, make sure it's also doing good, test with
# smaller models": Codex is the only labeller (run-on-pro.sh, Claude Code, is stopped), and models are tested first.
#
# Before every batch:
# - an exam waiting in real-review/codex-exams/ (`<name>.job`, lines MODEL=... and EFFORT=...) runs first: a fresh
#   exam folder (codex-exam.py prepare), that model on the exam's photos (pro-labeller-exam.md in front of the briefs),
#   its tokens recorded, its score written (codex-exam.py score); the job then moves to codex-exams/done/.
# - the model for the real batches is read from real-review/codex-settings (lines MODEL=... and EFFORT=...) when it is
#   there, else MODEL and EFFORT from the environment (default gpt-6-astra, high), so the model can change without a
#   restart.
# It runs beside the Claude runner (run-on-pro.sh) when the owner starts that too (2026-11-16: "make sure ... they
# don't check the same things"): photo-review.py next claims each batch's photos (claims.jsonl, KB_LABELLER=codex
# here), so the two never get the same photo. No batch starts after UNTIL ("YYYY-MM-DD HH:MM", optional). The plan's
# own limit is waited out (30 min at a time). Codex keeps its login in ~/.codex/auth.json, so this can be started over ssh, by the owner:
#   cd ~/Desktop/develop/jag-ar-en-tekanna && SANDBOX=off nohup caffeinate -i \
#     keyboard-from-photo/training/real/labelling/run-codex-on-pro.sh > /dev/null 2>&1 < /dev/null &
# It stops on PAUSE or DONE like run-on-pro.sh, and after 6 failures in a row that are not the plan's limit.
cd "$(dirname "$0")/../../../.." || exit 1
D=keyboard-from-photo/training/data/real-review
L=keyboard-from-photo/training/real/labelling
CODEX=${CODEX:-/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex}
PY=${PY:-$HOME/julhus-run/mlx-venv/bin/python}
EXAM=${EXAM:-$HOME/Desktop/develop/kb-codex-exam}
MODEL0=${MODEL:-gpt-6-astra}; EFFORT0=${EFFORT:-high}; UNTIL=${UNTIL:-}
PIDS=/tmp/kb-codex-labeller.pid
export KB_LABELLER=codex   # photo-review.py next: this runner's claims
log() { echo "$(date '+%m-%d %H:%M') $*" >> $D/codex-runner.log; }
if [ -f $PIDS ] && kill -0 "$(cat $PIDS)" 2>/dev/null; then echo "a Codex runner is going already ($(cat $PIDS))"; exit 1; fi
echo $$ > $PIDS
mkdir -p $D/codex-streams $D/codex-exams/done
# Codex's own sandbox: it writes only in its folder (and the temp folders), with the network on for the brief's text
# research; nothing asks for approval (nobody is there to give it). SAM 3 gets no Metal inside it (2026-11-15: "No
# Metal device available"), so a run there stops without a record; SANDBOX=off, started by the owner, runs Codex
# outside it, as run-on-pro.sh runs Claude Code with bypassPermissions
if [ "${SANDBOX:-on}" = off ]; then how=(--dangerously-bypass-approvals-and-sandbox)
else how=(-s workspace-write -c sandbox_workspace_write.network_access=true -c approval_policy='"never"'); fi

pick() {   # MODEL and EFFORT from a file of KEY=value lines (model ids and efforts are [a-z0-9.-] only)
  MODEL=$MODEL0; EFFORT=$EFFORT0
  [ -f "$1" ] || return 0
  while IFS='=' read -r k v; do
    [[ "$v" =~ ^[a-z0-9.-]+$ ]] || continue
    case $k in MODEL) MODEL=$v ;; EFFORT) EFFORT=$v ;; esac
  done < "$1"
}

codex_run() {   # codex_run <folder> <prompt> <stream> <stderr> [extra args]: one headless run; sets rc, recorded, limit
  local dir=$1 prompt=$2 stream=$3 out=$4; shift 4
  "$CODEX" exec --json -m "$MODEL" -c model_reasoning_effort="\"$EFFORT\"" "${how[@]}" "$@" \
    -C "$dir" - < "$prompt" > "$stream" 2> "$out"   # the prompt on stdin: no process shows the brief
  rc=$?
  /usr/bin/python3 $L/record-codex-usage.py "$stream" --note "$NOTE" >> $D/codex-runner.log 2>> "$out"
  recorded=$?
  limit=$( { grep -E '"type":"(error|turn\.failed)"' "$stream"; cat "$out"; } \
    | grep -oiE "usage limit[^\"]{0,120}|hit your [^\"]{0,120}|rate limit[^\"]{0,120}" | head -1)   # errors only
  [ $recorded -eq 4 ] && [ -z "$limit" ] && limit="the last rate_limits say a limit was reached"
}

log "runner $$ starts (default $MODEL0, effort $EFFORT0${UNTIL:+, until $UNTIL})"
fails=0
while [ ! -f $D/PAUSE ] && [ ! -f $D/DONE ]; do
  if [ -n "$UNTIL" ] && [[ "$(date '+%Y-%m-%d %H:%M')" > "$UNTIL" ]]; then log "past $UNTIL: ends"; break; fi
  out=$(mktemp); prompt=$(mktemp)
  job=$(ls $D/codex-exams/*.job 2>/dev/null | head -1)
  if [ -n "$job" ]; then
    name=$(basename "$job" .job); pick "$job"
    if ! $PY $L/codex-exam.py prepare --exam "$EXAM" >> $D/codex-runner.log 2>&1; then
      log "exam $name: prepare failed"; mv "$job" $D/codex-exams/done/; rm -f "$out" "$prompt"; continue
    fi
    { echo "Exam folder: \`$EXAM\`. You run as \`$MODEL\` (reasoning effort $EFFORT)."
      echo "The photos: $(cat "$EXAM"/keyboard-from-photo/training/data/real-review/exam-ids.txt)"; echo
      cat $L/pro-labeller-exam.md $L/pro-labeller-codex.md $L/pro-labeller.md; } > "$prompt"
    log "exam $name starts ($MODEL, effort $EFFORT)"
    NOTE="labeller exam $name"
    codex_run "$EXAM" "$prompt" $D/codex-exams/$name.stream.jsonl "$out" --skip-git-repo-check
    if [ -n "$limit" ] && [ $recorded -eq 3 ]; then   # the limit before any response: the job waits for the next window
      log "exam $name: the plan's limit before it began ($limit); waiting 30 min"; rm -f "$out" "$prompt"; sleep 1800; continue
    fi
    $PY $L/codex-exam.py score --exam "$EXAM" --stream $D/codex-exams/$name.stream.jsonl --name "$name" \
      > $D/codex-exams/$name.score.txt 2>&1
    mv "$job" $D/codex-exams/done/
    log "exam $name ended ($rc, usage $recorded)${limit:+: the plan limit: $limit}; score in codex-exams/$name.score.json"
    rm -f "$out" "$prompt"; [ -n "$limit" ] && sleep 1800
    continue
  fi
  pick $D/codex-settings
  { echo "You run as \`$MODEL\` (reasoning effort $EFFORT)."; echo
    cat $L/pro-labeller-codex.md $L/pro-labeller.md; } > "$prompt"
  stream=$D/codex-streams/$(date +%m%d-%H%M%S).jsonl
  log "batch starts ($MODEL, effort $EFFORT)"
  NOTE="real-photo review batch"
  codex_run "$PWD" "$prompt" "$stream" "$out"
  if [ -n "$limit" ]; then
    log "batch ended ($rc): the plan's limit: $limit; waiting 30 min"; rm -f "$out" "$prompt"; fails=0; sleep 1800; continue
  fi
  if [ $rc -ne 0 ] || [ $recorded -ne 0 ]; then
    fails=$((fails + 1)); log "batch failed (exit $rc, usage $recorded, $fails in a row): $(tail -3 "$out" | tr '\n' ' ' | cut -c1-300)"
    rm -f "$out" "$prompt"; [ $fails -ge 6 ] && { log "6 failures in a row: ends"; break; }
    sleep $((fails <= 3 ? 300 : 1800)); continue
  fi
  log "batch ended (0)"; rm -f "$out" "$prompt"; fails=0
done
rm -f $PIDS
