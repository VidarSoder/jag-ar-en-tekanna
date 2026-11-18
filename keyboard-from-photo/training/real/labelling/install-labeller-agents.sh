#!/bin/bash
# Installs the two labeller keepers (keep-labeller.sh claude, keep-labeller.sh codex) as launchd login agents on the
# MacBook Pro (~/Library/LaunchAgents/com.seetangent.labeller-{claude,codex}.plist) and starts them. Run on the Pro,
# over ssh is fine (the agents run in the owner's login session, not in the ssh one). Running it again reinstalls; that
# stops a runner its keeper started (launchd ends the job's process group), so run it between batches.
#   uninstall: install-labeller-agents.sh remove
#
#   keyboard-from-photo/training/real/labelling/install-labeller-agents.sh [remove]
set -e
REPO=$(cd "$(dirname "$0")/../../../.." && pwd)
KEEP=$REPO/keyboard-from-photo/training/real/labelling/keep-labeller.sh
# the owner's Terminal PATH, as far as the runners need it (claude in ~/.local/bin, node from nvm, Homebrew's python)
P="$HOME/.local/bin:$HOME/.nvm/versions/node/v22.10.0/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
for which in claude codex; do
  label=com.seetangent.labeller-$which
  plist=$HOME/Library/LaunchAgents/$label.plist
  launchctl bootout gui/$(id -u)/$label 2> /dev/null || true
  if [ "${1:-}" = remove ]; then rm -f "$plist"; echo "removed $label"; continue; fi
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$KEEP</string><string>$which</string></array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$P</string>
    <key>PYTHONDONTWRITEBYTECODE</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>300</integer>
  <key>StandardOutPath</key><string>/tmp/$label.out</string>
  <key>StandardErrorPath</key><string>/tmp/$label.out</string>
</dict>
</plist>
EOF
  plutil -lint "$plist" > /dev/null
  launchctl bootstrap gui/$(id -u) "$plist"
  echo "installed and started $label"
done
