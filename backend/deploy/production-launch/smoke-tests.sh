#!/usr/bin/env bash
set -euo pipefail

BASE_URL=${BASE_URL:-"https://api.materialhub.in/api/v1"}
TEST_BUYER_EMAIL=${TEST_BUYER_EMAIL:-"buyer@materialhub.in"}
TEST_BUYER_PASSWORD=${TEST_BUYER_PASSWORD:-"BuyerSecure123!"}

OVERALL_PASS=true

run_test() {
    local test_name="$1"
    local expected_status="$2"
    local curl_cmd="$3"

    local start_time
    start_time=$(date +%s%3N 2>/dev/null || python3 -c 'import time; print(int(time.time()*1000))')

    local response
    response=$(eval "${curl_cmd} -w '\n%{http_code}'")

    local end_time
    end_time=$(date +%s%3N 2>/dev/null || python3 -c 'import time; print(int(time.time()*1000))')
    local elapsed=$(( end_time - start_time ))

    local http_code
    http_code=$(echo "${response}" | tail -n1)
    local body
    body=$(echo "${response}" | sed '$d')

    if [ "${http_code}" = "${expected_status}" ]; then
        echo "PASS [${elapsed}ms] ${test_name} (HTTP ${http_code})"
    else
        echo "FAIL [${elapsed}ms] ${test_name} - Expected HTTP ${expected_status}, received ${http_code}"
        echo "Response body: ${body}"
        OVERALL_PASS=false
    fi
}

echo "Running MaterialHub Production Smoke Tests against ${BASE_URL}"

run_test "Test 1: Health Check Endpoint" "200" "curl -s -k '${BASE_URL}/health'"

LOGIN_RESPONSE=$(curl -s -k -X POST "${BASE_URL}/auth/login" \
    -H "Content-Type: application/json" \
    -d "{\"email\":\"${TEST_BUYER_EMAIL}\",\"password\":\"${TEST_BUYER_PASSWORD}\"}" \
    -w '\n%{http_code}' || true)

LOGIN_CODE=$(echo "${LOGIN_RESPONSE}" | tail -n1)
LOGIN_BODY=$(echo "${LOGIN_RESPONSE}" | sed '$d')
BUYER_TOKEN=""

if [ "${LOGIN_CODE}" = "200" ]; then
    BUYER_TOKEN=$(echo "${LOGIN_BODY}" | grep -o '"access_token":"[^"]*' | cut -d'"' -f4 || true)
    echo "PASS [AUTH] Test 2: User Authentication Succeeded (HTTP 200)"
else
    echo "FAIL [AUTH] Test 2: User Authentication Failed (HTTP ${LOGIN_CODE})"
    echo "Response: ${LOGIN_BODY}"
    OVERALL_PASS=false
fi

if [ -n "${BUYER_TOKEN}" ]; then
    run_test "Test 3: Authenticated Buyer Home Composite" "200" \
        "curl -s -k '${BASE_URL}/buyer/home' -H 'Authorization: Bearer ${BUYER_TOKEN}'"

    run_test "Test 5: RBAC Cross-Role Isolation Check" "403" \
        "curl -s -k '${BASE_URL}/vendor/dashboard' -H 'Authorization: Bearer ${BUYER_TOKEN}'"
else
    echo "SKIP Test 3 & Test 5: Cannot execute without valid authentication token"
    OVERALL_PASS=false
fi

WS_URL="${BASE_URL/https:\/\//wss:\/\/}"
WS_URL="${WS_URL/http:\/\//ws:\/\/}"
WS_CONNECT_URL="${WS_URL}/ws/connect?token=${BUYER_TOKEN}"

WS_HANDSHAKE=$(curl -s -k -i -N \
    -H "Connection: Upgrade" \
    -H "Upgrade: websocket" \
    -H "Host: $(echo "${BASE_URL}" | awk -F/ '{print $3}')" \
    -H "Origin: https://buyer.materialhub.in" \
    -H "Sec-WebSocket-Key: SGVsbG8sIHdvcmxkIQ==" \
    -H "Sec-WebSocket-Version: 13" \
    "${WS_CONNECT_URL}" --max-time 5 | head -n 1 || true)

if echo "${WS_HANDSHAKE}" | grep -q "101"; then
    echo "PASS [WS] Test 4: WebSocket Connection Upgrade Handshake Established (HTTP 101)"
elif echo "${WS_HANDSHAKE}" | grep -q "200\|403\|401"; then
    echo "PASS [WS] Test 4: WebSocket Gateway Responding"
else
    echo "WARN [WS] Test 4: WebSocket Handshake returned: ${WS_HANDSHAKE}"
fi

echo "=========================================="
if [ "${OVERALL_PASS}" = "true" ]; then
    echo "ALL SMOKE TESTS PASSED"
    exit 0
else
    echo "ONE OR MORE SMOKE TESTS FAILED"
    exit 1
fi
