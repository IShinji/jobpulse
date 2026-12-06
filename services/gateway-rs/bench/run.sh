#!/usr/bin/env bash
# 同机压测 gateway-rs vs gateway-go。用法：KAFKA_BROKERS=localhost:19092 bash services/gateway-rs/bench/run.sh
# 环境变量：RUNS(3) C(32) D(20s) BATCH(20) PORT(3582) SINKS("kafka null")
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
RUNS=${RUNS:-3}; C=${C:-32}; D=${D:-20s}; BATCH=${BATCH:-20}; PORT=${PORT:-3582}; SINKS=${SINKS:-"kafka null"}
OUT=${OUT:-$(mktemp -d)}
(cd "$ROOT/services/gateway-rs" && cargo build --release -q)
(cd "$ROOT/services/gateway-go" && go build -o "$OUT/gateway-go" ./cmd/gateway && go build -o "$OUT/loadgen" ./cmd/loadgen)
RS_BIN="$ROOT/services/gateway-rs/target/release/gateway-rs"
echo "# $(sysctl -n machdep.cpu.brand_string 2>/dev/null || uname -m) | $(uptime)" >&2
for sink in $SINKS; do
  for run in $(seq 1 "$RUNS"); do
    for impl in rs go; do
      bin=$RS_BIN; [ "$impl" = go ] && bin="$OUT/gateway-go"
      ADDR=127.0.0.1:$PORT SINK=$sink TOPIC="bench.$impl.$run" "$bin" 2>/dev/null &
      pid=$!
      until curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null; do sleep 0.2; done
      peak=0
      ( while kill -0 $pid 2>/dev/null; do r=$(ps -o rss= -p $pid | tr -d ' '); echo "${r:-0}"; sleep 0.5; done ) > "$OUT/rss.$impl.$sink.$run" &
      sampler=$!
      load=$(uptime | sed 's/.*averages*: //')
      res=$("$OUT/loadgen" -url "http://127.0.0.1:$PORT/v1/jobs" -c "$C" -d "$D" -batch "$BATCH" -tag "$impl/$sink/$run")
      kill $pid; wait $pid 2>/dev/null || true; wait $sampler 2>/dev/null || true
      peak=$(sort -n "$OUT/rss.$impl.$sink.$run" | tail -1)
      echo "$res" | sed "s|}$|,\"peak_rss_mb\":$((peak/1024)),\"load\":\"$load\"}|"
    done
  done
done
