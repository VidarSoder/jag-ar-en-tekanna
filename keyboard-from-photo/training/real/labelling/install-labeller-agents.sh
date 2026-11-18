#!/bin/bash
# Installs the two labeller keepers (keep-labeller.sh claude, keep-labeller.sh codex) as launchd login agents on the
# MacBook Pro (~/Library/LaunchAgents/com.seetangent.labeller-{claude,codex}.plist) and starts them. Each agent only
# opens a .command file in Terminal (hidden, in the background), and the keeper runs in that Terminal window: launchd's
# own jobs may not read ~/Desktop, where the checkout is, and Terminal may. Run on the Pro; over ssh is fine (the agents
# run in the owner's login session). Running it again opens a keeper only where none is going. To start a keeper by hand
# (after its Terminal window was closed): launchctl kickstart gui/$(id -u)/com.seetangent.labeller-<which>.
#   uninstall: install-labeller-agents.sh remove
#
#   keyboard-from-photo/training/real/labelling/install-labeller-agents.sh [remove]
set -e
REPO=$(cd "$(dirname "$0")/../../../.." && pwd)
KEEP=$REPO/keyboard-from-photo/training/real/labelling/keep-labeller.sh
# the owner's Terminal PATH, as far as the runners need it (claude in ~/.local/bin, node from nvm, Homebrew's python)
P="$HOME/.local/bin:$HOME/.nvm/versions/node/v22.10.0/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
CMD="$HOME/Library/Application Support/seetangent-labellers"
mkdir -p "$CMD"
for which in claude codex; do
  label=com.seetangent.labeller-$which
  plist=$HOME/Library/LaunchAgents/$label.plist
  launchctl bootout gui/$(id -u)/$label 2> /dev/null || true
  if [ "${1:-}" = remove ]; then rm -f "$plist" "$CMD/keep-$which.command"; echo "removed $label"; continue; fi
  mkdir -p "$HOME/Library/LaunchAgents"
  printf '#!/bin/bash\nexport PATH="%s" PYTHONDONTWRITEBYTECODE=1\ncd "%s" && exec /bin/bash "%s" %s\n' "$P" "$REPO" "$KEEP" $which > "$CMD/keep-$which.command"
  chmod +x "$CMD/keep-$which.command"
  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array><string>/usr/bin/open</string><string>-g</string><string>-j</string><string>-a</string><string>Terminal</string><string>$CMD/keep-$which.command</string></array>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>/tmp/$label.out</string>
  <key>StandardErrorPath</key><string>/tmp/$label.out</string>
</dict>
</plist>
EOF
  plutil -lint "$plist" > /dev/null
  launchctl bootstrap gui/$(id -u) "$plist"
  echo "installed and started $label"
done
