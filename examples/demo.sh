#!/usr/bin/env bash
# A deterministic example with scripted contributions and a temporary local board.
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export BOARD_ROOT="$scratch/.board" PYTHONPATH="$PWD/src" FAKE_HERDR_DIR="$scratch"
unset BOARD_GENERATION
board() { python3 -m frontier_council.cli "$@"; }
tick() { python3 -m frontier_council.waker --once --herdr-bin "$PWD/tests/fake_herdr.py" >/dev/null; }
submit() { BOARD_AGENT="$1" python3 -m frontier_council.submit "$2" "$task"; }
git init -q -b main "$scratch/library"
git -C "$scratch/library" -c user.email=test@example.com -c user.name=Demo -c commit.gpgsign=false commit -q --allow-empty -m "Start"
board init --repo "$scratch/library" --agents huey,dewey,louie >/dev/null
printf 'Staff entry Saturday 8 am. Visitor schedule Saturday 10 am to 2 pm.\n' > "$scratch/schedule.txt"
echo "Choose public hours." | board new Hours --decision-only --mandate examples/mandate.json --inspected --evidence "$scratch/schedule.txt"
tick
task=T001-hours
seats=(huey dewey louie)
for seat in "${seats[@]}"; do
  answer="Announce 8 am entry."
  if [[ $seat == dewey ]]; then answer="Announce 10 am to 2 pm."; fi
  printf '## Approach\n%s\n## Evidence\nSaturday schedule\n## Risks\nConfusing the two audiences.\n' "$answer" | submit "$seat" proposal
  if [[ -d $BOARD_ROOT/active/$task/proposals ]]; then exit 1; fi
done
tick
echo "The proposals are visible. Dewey questioned the earlier start."
for seat in "${seats[@]}"; do
  {
    for peer in "${seats[@]}"; do
      if [[ $peer == "$seat" ]]; then continue; fi
      printf '## On %s\n' "$peer"
      if [[ $peer == dewey ]]; then echo "Check for an earlier visitor exception."
      else echo "Staff entry does not establish visitor hours."; fi
    done
    printf '## Preference\nDewey. The visitor schedule resolves the ambiguity.\n'
  } | submit "$seat" critique
done
tick
board objection "$task" O1 --source critiques/dewey.md --quote "Staff entry does not establish visitor hours." --test "Compare both entries."
board resolve "$task" O1 --position resolved --outcome "The 8 am entry is staff only."
echo "Open Saturday 10 am to 2 pm." > "$scratch/result.md"
board accept "$task" --file "$scratch/result.md" --by editor --recorder facilitator --verification "Visitor schedule confirms both times."
tick
board history
python3 - "$BOARD_ROOT/done/$task/accepted.json" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    print("Accepted:", json.load(f)["text"].strip())
PY
