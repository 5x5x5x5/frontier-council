# Running a Council task

Use the updated CLI and waker together. A running waker retains its old code until restarted.
Keep the existing code workflow for software. No conversion of older boards is needed.
The examples assume BOARD_ROOT is set. Replace TASK with the full ID and SHA with the full
reviewed commit from `board status`.

## Frame the decision

Save a mandate as JSON. Keep the request verbatim and distinguish any interpretation.

```json
{
  "requester": "editor",
  "request": "Which passages support the timeline?",
  "interpretation": "List the dated events and flag ambiguous ordering.",
  "audience": "copy desk",
  "question": "Can we publish this chronology?",
  "evidence": "Check each date against the source transcript.",
  "framer": "operator",
  "authority": "editor",
  "authorization": "Editorial brief, paragraph 2"
}
```

Inspect each input including comments, outlines, filenames and embedded answers. Use
only the minimum necessary context. Supply distinct UTF-8 regular files. The operator's
`--inspected` flag attests to this check. Frontier Council embeds their contents and SHA-256
digests in task.md. Every seat receives the same snapshot. A changed body blocks
brief retrieval and submission. A checksum cannot detect a spoiler already in the original.
For a controlled reading, start fresh sessions with restricted input access. If exposed,
record what was seen, retire the contaminated run and repeat with clean inputs.

Choose one intake command.

```sh
board new "Check dates" --decision --document report.md --mandate mandate.json --file goal.md --evidence transcript.txt --inspected
board new "Prepare notes" --document notes.md --mandate mandate.json --file goal.md
board new "Publish chronology?" --decision-only --mandate mandate.json --file goal.md
```

The first uses blind proposals and critiques, then `board decide TASK --implementer SEAT
--file plan.md`, implementation and peer review. The second commissions a direct draft
with just the implementer's report. The third stops after critiques for a human decision.
Code tasks can use the same mandate and evidence options.

## Preserve dissent

After reveal, quote the source exactly. Use one ID per material objection. Examples below
assume the named files and quoted wording exist.

```sh
board objection TASK O1 --source critiques/agy.md --quote "The date is uncertain" --test "Check the recording at 13 minutes"
board resolve TASK O1 --outcome "Recording gives the month only" --position disputed
board resolve TASK O1 --outcome "Revision 3 now gives only the month" --position resolved
```

The operator records each position and links the author's actual statement in the outcome.
Both `could-accept` and `disputed` remain open. An operator disposition never creates a
peer approval. Objections persist through holds. Use `board resume TASK` after a review
hold to authorize another revision. A reviewer requesting changes still blocks ordinary
document acceptance. Use `board reject TASK --file note.md` for further work after approval.

## Verify before closing

Check factual claims directly. For consequential reader judgments, collect an unaided
reaction from a fresh reader before sharing criticisms. Compare masked versions in varied
order for claims about edits. Record what was checked, findings, limits and where to
find the evidence. Narrow claims that remain untested. The reader has no vote.

```sh
board accept TASK --sha SHA --by editor --recorder operator --verification "Checked dates against lines 20-48. Only month precision supported."
board accept TASK --file decision.md --by editor --recorder operator --verification "Transcript lines 20-48 support release with qualified dates."
```

Use the first for documents and the second for decision-only work. Add `--with-dissent`
when objections remain open. This records qualified acceptance. The authority must match
the mandate. The operator is responsible for verifying identity and authority.
The document comes from the specified commit at the declared path. Reviewers must approve
the same revision and commit. The archive preserves exact text, digest, references, evidence,
authority and recorder in accepted.json. The branch remains available. Main stays unchanged.
A repeated identical command returns the same digest, including after archival.
Use `board cancel TASK --abandon "reason"` to distinguish abandonment from cancellation.
Run `board history` for deterministic JSON lines. Unknown historical outcomes remain unknown.

## Recovery and incident notes

Status separates delivery, brief retrieval and staged submission. A receipt proves retrieval
only. `board brief SEAT` is a preview. Launch generations distinguish earlier processes.
A permission alert can arrive after delivery. Check the pane, acknowledge the alert and
avoid prompting an agent already working. For uncertain delivery inspect the pane and
status before `board retry TASK SEAT`. Retry clears that outstanding receipt and marker.
A delivery timeout still applies. Legacy launches use the legacy generation until relaunched.

Use `board journal TASK incident --file incident.json` with symptom, source, remedy,
result and uncertainty. Separate observation from inference. For proposed permanent rules
include legitimate actions affected and retirement criteria. Use `board journal TASK usage
--file usage.json` with period, units, usage, attribution, basis and operator_minutes.
State measured, estimated or unknown. Separate subscription spend and API estimates.
These JSON records live under waker/operator and stay out of briefs and history.
Same-account processes can read the files. Keep confidential information elsewhere.

The launcher records version output, launch flag and instruction fingerprints and optional
BOARD_PROFILE_ID and BOARD_MEMORY_MODE labels. Missing labels are unknown. After changes
to permissions or Git access, use a disposable board to retrieve a brief, stage a proposal,
commit from a linked worktree, review a Git archive, restart and inspect delivery status.
Do this before relying on a new harness for consequential work.
