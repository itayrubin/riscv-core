#!/usr/bin/env bash
# Constrained-random regression: generate a program, run it through a core in
# lockstep with the C++ model, repeat. Any seed that fails is reproducible by
# regenerating that exact program.
#
#   ./scripts/random_regress.sh                  200 seeds, pipelined core
#   ./scripts/random_regress.sh 50 core          50 seeds, single-cycle core
#   ./scripts/random_regress.sh 1000 core_pipelined

set -u
SEEDS=${1:-200}
DUT=${2:-core_pipelined}
FAILED=()

echo "running $SEEDS random programs against $DUT"
for seed in $(seq 1 "$SEEDS"); do
    python3 tb/random_program.py --seed "$seed" >/dev/null
    if make DUT="$DUT" MODULE=test_random >/tmp/rr_$seed.log 2>&1; then
        printf '.'
    else
        printf 'F'
        FAILED+=("$seed")
    fi
    [ $((seed % 50)) -eq 0 ] && printf ' %d\n' "$seed"
done
echo

if [ ${#FAILED[@]} -eq 0 ]; then
    echo "all $SEEDS seeds passed"
else
    echo "FAILED seeds: ${FAILED[*]}"
    echo "reproduce one with:"
    echo "  python3 tb/random_program.py --seed ${FAILED[0]} && make DUT=$DUT MODULE=test_random"
    echo "logs are in /tmp/rr_<seed>.log"
    exit 1
fi