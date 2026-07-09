#!/bin/bash
# Hourly 24h-closer paper sweep. Fails loudly (no exit-0 masking) so a silent
# breakage is visible in launchd's StandardErrorPath.
set -euo pipefail
export PATH="/Users/tomernahumi/.local/bin:$PATH"
BIN="/Users/tomernahumi/.polymath/venv/bin/polymath"
EXPLORE_LEDGER="/Users/tomernahumi/.polymath/explore_bets.jsonl"
echo "===== $(date -u +%Y-%m-%dT%H:%M:%SZ) sweep ====="
"$BIN" explore --window-hours 24 --max-candidates 150 --ledger "$EXPLORE_LEDGER"
"$BIN" settle --ledger "$EXPLORE_LEDGER"
