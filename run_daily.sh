#!/bin/bash
# Daily driver for the directional pilot. Runs entirely outside ~/Documents so
# macOS TCC doesn't block the launchd-spawned process.
set -u
export PATH="/Users/tomernahumi/.local/bin:$PATH"   # for the `claude` CLI
BIN="/Users/tomernahumi/.polymath/venv/bin/polymath"
LEDGER="/Users/tomernahumi/.polymath/pilot.jsonl"
LOG="/Users/tomernahumi/.polymath/pilot.log"
STATE="/Users/tomernahumi/.polymath/notified.json"
{
  echo "===== $(date -u +%Y-%m-%dT%H:%M:%SZ) ====="
  echo "--- settle ---"
  "$BIN" settle --ledger "$LEDGER"
  echo "--- bet ---"
  "$BIN" bet --ledger "$LEDGER"
  echo "--- notify ---"
  # Push only genuine outcome bets that clear the strict bar to the 'betit' ntfy
  # topic. Reuses the bets `bet` just logged (no extra research); de-dups via STATE.
  "$BIN" notify --topic betit --ledger "$LEDGER" --state "$STATE"
  echo ""
} >> "$LOG" 2>&1
