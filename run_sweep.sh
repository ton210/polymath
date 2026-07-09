#!/bin/bash
# 8h opportunity engine: settle + bet + notify, then refresh explore pool.
# Fails loudly (no exit-0 masking) so a silent breakage is visible in
# launchd's StandardErrorPath.
set -euo pipefail
export PATH="/Users/tomernahumi/.local/bin:$PATH"
BIN="/Users/tomernahumi/.polymath/venv/bin/polymath"
EXPLORE_LEDGER="/Users/tomernahumi/.polymath/explore_bets.jsonl"
LEDGER="/Users/tomernahumi/.polymath/pilot.jsonl"
REAL_LEDGER="/Users/tomernahumi/.polymath/real_bets.jsonl"
SHADOW_LEDGER="/Users/tomernahumi/.polymath/shadow_bets.jsonl"
STATE="/Users/tomernahumi/.polymath/notified.json"
BANKROLL=726
echo "===== $(date -u +%Y-%m-%dT%H:%M:%SZ) sweep ====="
"$BIN" settle --ledger "$LEDGER"
"$BIN" settle --ledger "$REAL_LEDGER"
"$BIN" settle --ledger "$SHADOW_LEDGER"
"$BIN" bet --ledger "$LEDGER"
"$BIN" notify --topic betit --ledger "$LEDGER" --state "$STATE" --no-always \
   --bankroll "$BANKROLL" --real-ledger "$REAL_LEDGER" --shadow-ledger "$SHADOW_LEDGER"
"$BIN" explore --window-hours 24 --max-candidates 150 --ledger "$EXPLORE_LEDGER"
"$BIN" settle --ledger "$EXPLORE_LEDGER"
