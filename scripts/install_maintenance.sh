#!/bin/bash
set -euo pipefail
[[ $(id -u) == 0 ]]
payload=$(realpath "$1")
install -m 0755 "$payload/scripts/system_maintenance.py" /usr/local/libexec/ftx-system-maintenance
install -d -m 0700 /var/lib/ftx-system-maintenance
cat > /etc/systemd/system/ftx-system-check.service <<'EOF'
[Unit]
Description=Check assistant OS and security updates
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/libexec/ftx-system-maintenance check
TimeoutStartSec=20min
EOF
cat > /etc/systemd/system/ftx-system-check.timer <<'EOF'
[Unit]
Description=Daily assistant OS update check
[Timer]
OnCalendar=*-*-* 03:00:00 America/Los_Angeles
RandomizedDelaySec=15min
Persistent=true
[Install]
WantedBy=timers.target
EOF
cat > /etc/systemd/system/ftx-system-update.service <<'EOF'
[Unit]
Description=Install assistant OS and security patches while idle
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/libexec/ftx-system-maintenance weekly
TimeoutStartSec=45min
EOF
cat > /etc/systemd/system/ftx-system-update.timer <<'EOF'
[Unit]
Description=Weekly idle assistant OS updates
[Timer]
OnCalendar=Sun *-*-* 04:00:00 America/Los_Angeles
Persistent=true
[Install]
WantedBy=timers.target
EOF
# One scheduler owns updates; avoid conflicting vendor/Ubuntu unattended jobs.
cat > /etc/apt/apt.conf.d/90-ftx-maintenance <<'EOF'
APT::Periodic::Enable "0";
APT::Periodic::Update-Package-Lists "0";
APT::Periodic::Unattended-Upgrade "0";
EOF
systemctl disable --now apt-daily.timer apt-daily-upgrade.timer
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/ftx-system-{check,update}.{service,timer}
systemctl enable --now ftx-system-check.timer ftx-system-update.timer
