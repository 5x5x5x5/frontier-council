#!/usr/bin/env bash
# Bring a board's agents and waker up in Herdr, and check that each agent can use the board.
# Restart only matching agent sessions and only when explicitly requested.
#
# Usage: scripts/launch-agents.sh <board-root> [--restart] [<agent>:<kind> ...]
#   <agent>:<kind>  an agent from config.toml and its harness: claude, codex or agy.
#                   Needed on the first run. Later runs reuse the last list.
#   --restart       restart every agent, for fresh sessions or to test a harness update
# Example: scripts/launch-agents.sh ../ws/.board huey:claude dewey:codex louie:agy
# Needs a running Herdr server (`herdr`, or `herdr server` for headless).
# Requires Bash 4+, Python 3.11+, Herdr and the selected agent CLIs.
set -euo pipefail

board=$(realpath "$1")
shift
restart=""
if [ "${1:-}" = --restart ]; then restart=1 && shift; fi
specs=$board/waker/launch-specs
if [ $# -gt 0 ]; then printf '%s\n' "$@" >"$specs"; fi
[ -s "$specs" ] || { echo "Name the agents: $0 $board huey:claude dewey:codex ..." >&2; exit 2; }
mapfile -t specs <"$specs"
herdr agent list >/dev/null 2>&1 ||
  { echo "Herdr is not running. Start it with \`herdr\`, then run this again." >&2; exit 1; }
export BOARD_ROOT=$board

# q <expression> [args]: evaluate a Python expression on the `result` of Herdr's JSON.
q() { python3 -c 'import json,sys; r=json.load(sys.stdin)["result"]; print(eval(sys.argv[1]) or "")' "$@"; }
pane_id() { q '(r.get("root_pane") or r["pane"])["pane_id"]'; }
agent_field() { herdr agent get "$1" 2>/dev/null | q "r['agent']['$2']" 2>/dev/null || true; }
# A pane sitting in this directory with no agent in it.
free_pane() { herdr pane list | q 'next((p["pane_id"] for p in r["panes"] if p["cwd"] == sys.argv[2] and not p.get("agent")), "")' "$1"; }
# One line per process: a harness can have helpers, such as MCP servers, beside it.
running() { herdr pane process-info --pane "$1" | q '"\n".join(f["cmdline"] for f in r["process_info"]["foreground_processes"])'; }
setting() { python3 -c 'import sys,tomllib; c=tomllib.load(open(sys.argv[1],"rb")); print(c["repo"] if sys.argv[2]=="repo" else c["agents"][sys.argv[2]][sys.argv[3]])' "$board/config.toml" "$@"; }
nap() { python3 -c 'import time; time.sleep(1)'; }

# A harness that updated itself starts with the new version the next time it is launched.
versions=$(for kind in $(printf '%s\n' "${specs[@]##*:}" | sort -u); do echo "$kind $("$kind" --version 2>&1 | head -1)"; done)
if [ -f "$board/waker/harness-versions" ] && [ "$versions" != "$(cat "$board/waker/harness-versions")" ]; then
  echo "Harness versions changed since the last launch (< before, > now):"
  diff "$board/waker/harness-versions" <(echo "$versions") | grep '^[<>]' || true
  [ -n "$restart" ] || echo "Agents left running still use the old version. Run with --restart when the board is quiet to check the new one."
fi
echo "$versions" >"$board/waker/harness-versions"

last="" started=()
for spec in "${specs[@]}"; do
  agent=${spec%%:*} kind=${spec##*:}
  worktree=$(setting "$agent" worktree) name=$(setting "$agent" herdr_name) staging=$board/staging/$agent
  case $kind in
    claude) args=(--add-dir "$staging") ;;
    codex) args=(-s workspace-write --add-dir "$staging") ;;
    agy) args=(--add-dir "$staging") ;;
    *) echo "unknown kind: $kind" >&2; exit 2 ;;
  esac

  pane=$(agent_field "$name" pane_id)
  if [ -n "$pane" ]; then
    last=$pane
    if ! running "$pane" | grep -qF -- " ${args[*]}"; then
      echo "Existing agent $name has different flags. Inspect the pane before launching." >&2
      exit 1
    fi
    if [ -z "$restart" ]; then
      echo "$agent: running, left alone"
      continue
    fi
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      [ -n "$(agent_field "$name" pane_id)" ] || break
      herdr agent send-keys "$name" ctrl+c ctrl+c >/dev/null 2>&1 || true
      nap
    done
    if [ -n "$(agent_field "$name" pane_id)" ]; then echo "Still running: $name" >&2; exit 1; fi
  else
    pane=$(free_pane "$worktree")
    if [ -z "$pane" ] && [ -z "$last" ]; then
      pane=$(herdr workspace create --label frontier-council --cwd "$worktree" --no-focus | pane_id)
    elif [ -z "$pane" ]; then
      pane=$(herdr pane split "$last" --direction right --cwd "$worktree" --no-focus | pane_id)
    fi
    last=$pane
  fi
  generation=$(python3 -c 'import uuid; print(uuid.uuid4())')
  # Record only identifiers and fingerprints. Never copy private instructions.
  python3 - "$board" "$worktree" "$agent" "$kind" "$generation" "${args[@]}" <<'PYTHON'
import hashlib, json, os, pathlib, sys
board, worktree, agent, kind, generation, *flags = sys.argv[1:]
root = pathlib.Path(board) / "waker"
instructions = {}
for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
    path = pathlib.Path(worktree) / name
    if path.is_file():
        instructions[name] = hashlib.sha256(path.read_bytes()).hexdigest()
record = dict(agent=agent, kind=kind, generation=generation,
              versions=(root / "harness-versions").read_text().splitlines(),
              flags_sha256=hashlib.sha256(json.dumps(flags).encode()).hexdigest(),
              profile=os.getenv("BOARD_PROFILE_ID", "unknown"),
              memory=os.getenv("BOARD_MEMORY_MODE", "unknown"), instructions=instructions)
directory = root / "operator"
directory.mkdir(mode=0o700, exist_ok=True)
(directory / f"launch-{generation}.json").write_text(json.dumps(record, indent=2))
PYTHON
  printf "%s\n" "$generation" > "$board/staging/$agent/generation.tmp"
  mv "$board/staging/$agent/generation.tmp" "$board/staging/$agent/generation"
  herdr pane run "$pane" "$(printf 'cd %q && export BOARD_ROOT=%q BOARD_AGENT=%q BOARD_GENERATION=%q && clear' "$worktree" "$board" "$agent" "$generation")" >/dev/null
  nap
  # Exit 1 with agent_not_ready means a start-up dialog is showing. The name is still set.
  herdr agent start "$name" --kind "$kind" --pane "$pane" --timeout 60000 -- "${args[@]}" >/dev/null 2>&1 || true
  started+=("$agent")
done

if flock -n "$board/waker/lock" true; then
  pane=$(free_pane "$board")
  [ -n "$pane" ] || pane=$(herdr pane split "$last" --direction down --ratio 0.75 --cwd "$board" --no-focus | pane_id)
  herdr pane run "$pane" "$(printf 'board-waker --board %q' "$board")" >/dev/null
  echo "waker: started in pane $pane"
else
  echo "waker: running"
fi

# Each agent started above proves it can use the board: it runs `board-submit brief`, which
# leaves staging/<agent>/seen. Check outstanding work before retrying a prior delivery.
failed="" probing=()
for agent in "${started[@]}"; do
  name=$(setting "$agent" herdr_name) state=$(agent_field "$name" agent_status)
  if [ "$state" != idle ] && [ "$state" != "done" ]; then
    echo "$agent: ${state:-not running}. Attach with \`herdr\`, deal with what its pane shows, then run this again."
    failed=1
  elif board brief "$agent" | grep -q '^Nothing is assigned'; then
    rm -f "$board/staging/$agent/seen"
    herdr agent prompt "$name" "[board] check: Run: board-submit brief" >/dev/null && probing+=("$agent")
  else
    echo "$agent: started. Check board status and the pane. Use board retry TASK $agent only if needed."
  fi
done
SECONDS=0
for agent in "${probing[@]}"; do
  until [ -e "$board/staging/$agent/seen" ] || [ $SECONDS -ge 120 ]; do nap; done
  if [ -e "$board/staging/$agent/seen" ]; then
    echo "$agent: started, and it reached the board"
  else
    echo "$agent: started, but it did not run \`board-submit brief\` within 2 minutes. Attach with \`herdr\` and look at its pane."
    failed=1
  fi
done
[ -z "$failed" ]
