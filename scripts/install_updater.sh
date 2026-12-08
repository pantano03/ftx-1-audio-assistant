#!/bin/bash
# Bootstrap a root-owned trust anchor and an independent unprivileged worker.
set -euo pipefail
[[ $(id -u) == 0 ]] || { echo 'Run with sudo.'; exit 1; }
payload=$(realpath "$1")
public_key=$(realpath "$2")
assistant_user=${3:-orangepi}
[[ "$assistant_user" =~ ^[a-z_][a-z0-9_-]*$ ]]
assistant_home=$(getent passwd "$assistant_user" | cut -d: -f6)
assistant_uid=$(id -u "$assistant_user")
app="$assistant_home/ftx-assistant"
[[ -x "$app/.venv/bin/python" && -r "$payload/updater/core.py" && -r "$public_key" ]]
/usr/bin/openssl pkey -pubin -in "$public_key" -noout
install -d -m 0755 /usr/local/lib/ftx-assistant-updater /etc/ftx-assistant-updates
install -m 0644 "$payload/updater/core.py" "$payload/updater/worker.py" /usr/local/lib/ftx-assistant-updater/
install -m 0644 "$public_key" /etc/ftx-assistant-updates/publisher-public.pem
/usr/bin/python3 - "$assistant_home" <<'PY'
import json,sys
from pathlib import Path
home=Path(sys.argv[1])
config=dict(repository='pantano03/ftx-1-audio-assistant',platform='orangepi5max-jammy-arm64-v1',
            root=str(home/'ftx-assistant'),state=str(home/'.local/state/ftx-assistant-updates'),
            public_key='/etc/ftx-assistant-updates/publisher-public.pem')
Path('/etc/ftx-assistant-updates/config.json').write_text(json.dumps(config,indent=2)+'\n')
PY
chmod 0644 /etc/ftx-assistant-updates/config.json
install -d -m 0700 -o "$assistant_user" -g "$assistant_user" "$assistant_home/.local/state/ftx-assistant-updates"
unit_dir="$assistant_home/.config/systemd/user"
install -d -m 0755 -o "$assistant_user" -g "$assistant_user" "$unit_dir"
cat > "$unit_dir/ftx-assistant-updater.service" <<EOF
[Unit]
Description=Verify and install signed FTX assistant releases

[Service]
Type=oneshot
ExecStart=$app/.venv/bin/python /usr/local/lib/ftx-assistant-updater/worker.py run
TimeoutStartSec=180
UMask=0077
NoNewPrivileges=yes
EOF
cat > "$unit_dir/ftx-assistant-updater.timer" <<'EOF'
[Unit]
Description=Recover and verify pending assistant installations

[Timer]
OnBootSec=20
OnUnitActiveSec=30
Unit=ftx-assistant-updater.service

[Install]
WantedBy=timers.target
EOF
chown "$assistant_user:$assistant_user" "$unit_dir"/ftx-assistant-updater.{service,timer}
cat > "$unit_dir/ftx-assistant-release-check.service" <<EOF
[Unit]
Description=Check signed assistant releases without installing or speaking

[Service]
Type=oneshot
ExecStart=$app/.venv/bin/python /usr/local/lib/ftx-assistant-updater/worker.py check
TimeoutStartSec=120
SuccessExitStatus=2
Nice=10
IOSchedulingClass=idle
UMask=0077
NoNewPrivileges=yes
EOF
cat > "$unit_dir/ftx-assistant-release-check.timer" <<'EOF'
[Unit]
Description=Daily signed assistant release check

[Timer]
OnCalendar=*-*-* 03:30:00 America/Los_Angeles
RandomizedDelaySec=15min
Persistent=true

[Install]
WantedBy=timers.target
EOF
chown "$assistant_user:$assistant_user" "$unit_dir"/ftx-assistant-release-check.{service,timer}
runuser -u "$assistant_user" -- env XDG_RUNTIME_DIR="/run/user/$assistant_uid" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$assistant_uid/bus" systemctl --user daemon-reload
runuser -u "$assistant_user" -- env XDG_RUNTIME_DIR="/run/user/$assistant_uid" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$assistant_uid/bus" systemctl --user enable --now ftx-assistant-updater.timer
runuser -u "$assistant_user" -- env XDG_RUNTIME_DIR="/run/user/$assistant_uid" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$assistant_uid/bus" systemctl --user enable --now ftx-assistant-release-check.timer
printf 'SIGNED ASSISTANT UPDATER CONFIGURED\n'
