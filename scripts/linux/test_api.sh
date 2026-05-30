#!/usr/bin/env bash
# Usage: bash test_api.sh [base_url]
# Defaults to http://localhost:9502

BASE="${1:-http://localhost:9502}"
PASS=0
FAIL=0

pass() { echo "  [PASS] $1"; ((PASS++)) || true; }
fail() { echo "  [FAIL] $1  (HTTP $2)"; ((FAIL++)) || true; }

get() {
    local label="$1" path="$2"
    local code
    code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 30 "$BASE$path")
    [[ "$code" == "200" ]] && pass "$label" || fail "$label" "$code"
}

post() {
    local label="$1" path="$2" body="${3:-{}}"
    local code
    code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 15 \
        -X POST -H "Content-Type: application/json" -d "$body" "$BASE$path")
    [[ "$code" == "200" ]] && pass "$label" || fail "$label" "$code"
}

echo ""
echo "======================================================="
echo "  tinySA API Test Suite"
echo "======================================================="
echo "  Target : $BASE"
echo "  Tip    : start the API first with scripts/linux/start_api.sh"
echo ""

echo "[ Connectivity ]"
get  "Root info           GET /"                      "/"
get  "Device status       GET /device"                "/device"

echo ""
echo "[ Device ]"
post "Connect             POST /device/connect"       "/device/connect"
get  "Command list        GET /device/commands"       "/device/commands"

echo ""
echo "[ Spectrum ]"
get  "Frequencies         GET /frequencies"           "/frequencies"
echo "  [    ] Scan (101 pts) — may take a few seconds ..."
get  "Spectrum scan       GET /scan"                  "/scan?center_mhz=374.46&span_mhz=130&points=101"
echo "  [    ] Spot measure 315 MHz ..."
get  "Spot measure        GET /measure"               "/measure?frequency_mhz=315&bandwidth_khz=50"
echo "  [    ] Measure targets ..."
get  "Target levels       GET /measure/targets"       "/measure/targets"
get  "Raw data ch0        GET /data/0"                "/data/0"

echo ""
echo "[ Survey ]"
get  "List waypoints      GET /survey/waypoints"      "/survey/waypoints"

echo ""
TOTAL=$((PASS + FAIL))
echo "======================================================="
if [[ $FAIL -eq 0 ]]; then
    printf "  Results: %d / %d passed — all good!\n" "$PASS" "$TOTAL"
else
    printf "  Results: %d / %d passed  (%d FAILED)\n" "$PASS" "$TOTAL" "$FAIL"
fi
echo "======================================================="
echo ""
exit "$FAIL"
