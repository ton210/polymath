#!/bin/bash
# Daily driver for the directional pilot. Runs entirely outside ~/Documents so
# macOS TCC doesn't block the launchd-spawned process.
set -u
export PATH="/Users/tomernahumi/.local/bin:$PATH"   # for the `claude` CLI
BIN="/Users/tomernahumi/.polymath/venv/bin/polymath"
LEDGER="/Users/tomernahumi/.polymath/pilot.jsonl"
REAL_LEDGER="/Users/tomernahumi/.polymath/real_bets.jsonl"
SHADOW_LEDGER="/Users/tomernahumi/.polymath/shadow_bets.jsonl"
LOG="/Users/tomernahumi/.polymath/pilot.log"
STATE="/Users/tomernahumi/.polymath/notified.json"
BANKROLL=726
EXPLORE_LEDGER="/Users/tomernahumi/.polymath/explore_bets.jsonl"
{
  echo "===== $(date -u +%Y-%m-%dT%H:%M:%SZ) ====="
  echo "--- settle ---"
  "$BIN" settle --ledger "$LEDGER"
  echo "--- settle real ---"
  "$BIN" settle --ledger "$REAL_LEDGER"
  echo "--- settle shadow ---"
  "$BIN" settle --ledger "$SHADOW_LEDGER"
  echo "--- bet ---"
  "$BIN" bet --ledger "$LEDGER"
  echo "--- notify ---"
  # Push only genuine outcome bets that clear the strict bar to the 'betit' ntfy
  # topic, each sized off BANKROLL. Reuses the bets `bet` just logged (no extra
  # research); de-dups via STATE; records alerted bets to REAL_LEDGER for P&L.
  "$BIN" notify --topic betit --ledger "$LEDGER" --state "$STATE" --no-always \
     --bankroll "$BANKROLL" --real-ledger "$REAL_LEDGER" --shadow-ledger "$SHADOW_LEDGER"
  echo "--- explore (paper, sports) ---"
  "$BIN" explore --window-hours 720 --max-candidates 400 --ledger "$EXPLORE_LEDGER"
  echo "--- settle explore ---"
  "$BIN" settle --ledger "$EXPLORE_LEDGER"
  echo "--- report ---"
  "$BIN" report --topic betit --real-ledger "$REAL_LEDGER" --explore-ledger "$EXPLORE_LEDGER"
  echo ""
} >> "$LOG" 2>&1
