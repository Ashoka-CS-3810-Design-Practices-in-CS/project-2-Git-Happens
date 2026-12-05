#!/bin/bash
# Scheduled jobs on the live site (E3, X3, L4). Runs after every deploy.
#   every 15 minutes: run matching again where it failed      (retry_matching)
#   every day 03:00 IST (21:30 UTC): expire reports after 90 days (expire_reports)
set -euo pipefail

# Amazon Linux 2023 has no cron by default
if ! command -v crond >/dev/null 2>&1; then
  dnf install -y cronie
fi
systemctl enable --now crond

PY='/var/app/venv/*/bin/python'
JOB=/var/app/current/scripts/eb_job.py
LOG=/var/log/lostfound-jobs.log
touch "$LOG"

cat > /etc/cron.d/lostfound <<CRON
SHELL=/bin/bash
*/15 * * * * root $PY $JOB retry_matching >> $LOG 2>&1
30 21 * * * root $PY $JOB expire_reports >> $LOG 2>&1
CRON
chmod 644 /etc/cron.d/lostfound
