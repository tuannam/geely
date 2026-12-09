#!/bin/zsh
# Daily timer for the "Build car table" workflow (tuannam/geely).
#
# GitHub's own schedule cron silently drops ticks, so a launchd agent on the
# Mac dispatches the workflow hourly (06:05-13:05 Melbourne) instead.
# `gh workflow run` creates a workflow_dispatch event, and the workflow's gate
# treats dispatches as manual and ALWAYS builds — so the once-per-day dedup
# lives here: only dispatch when no successful run exists yet for the current
# Melbourne day. Failed builds are retried by the next hourly tick (catch-up).
#
# Install: copy geely-table-timer.plist to ~/Library/LaunchAgents and
#   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.geely-table-timer.plist
# Logs: ~/Library/Logs/geely-table-timer.log

REPO="tuannam/geely"
WORKFLOW="build-table.yml"
HERE="${0:A:h}"

TODAY=$(TZ=Australia/Melbourne date +%F)
MIDNIGHT_EPOCH=$(TZ=Australia/Melbourne date -j -f "%Y-%m-%d %H:%M:%S" \
                 "$TODAY 00:00:00" +%s) || exit 0
CUTOFF_UTC=$(date -u -r "$MIDNIGHT_EPOCH" +%Y-%m-%dT%H:%M:%SZ)

# How many successful runs since midnight Melbourne?
if ! N=$(gh run list --repo "$REPO" --workflow "$WORKFLOW" --limit 50 \
        --json conclusion,createdAt \
        --jq "[.[] | select(.conclusion == \"success\" and .createdAt >= \"$CUTOFF_UTC\")] | length" \
        2>/dev/null); then
    echo "$(date '+%F %T'): run-history check failed (gh auth/network?) — skipping this tick" >&2
    exit 0
fi

if [ "${N:-0}" -gt 0 ] 2>/dev/null; then
    echo "$(date '+%F %T'): $N successful run(s) already today (Melbourne) — not dispatching"
    exit 0
fi

echo "$(date '+%F %T'): no successful run today yet — dispatching $WORKFLOW"
if gh workflow run "$WORKFLOW" --repo "$REPO" --ref main; then
    echo "$(date '+%F %T'): dispatched OK"
else
    echo "$(date '+%F %T'): dispatch FAILED" >&2
    exit 1
fi
