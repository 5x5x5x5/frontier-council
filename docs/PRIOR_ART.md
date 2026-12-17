# How AI agents work together

An annotated reading guide to multi-agent deliberation, coordination and evaluation.
Sources reviewed December 17, 2026.

One question connects these projects. **When several agents contribute to a good
answer, which part of the process made the difference?** One agent may have spotted
an overlooked fact, a critic may have exposed a mistake, or a test may have settled
a disagreement that conversation alone could never resolve.

The projects below describe working mechanisms. The papers report results under
specific experimental conditions. The study ideas at the end are open questions.

## Giving several agents the same problem

### [LLM Council](https://github.com/karpathy/llm-council) · working prototype

Andrej Karpathy sends the same question to several models. Each gets a chance to
answer before seeing the others. Models then rank responses with author names
hidden. A designated chairman sees the responses and rankings and writes a final
answer.

The interesting artifact is the gap between the rankings and the synthesis. A
poorly ranked answer can contain one decisive fact. Follow that fact through the
chairman's response to see how the final writer uses the reviews. Hiding names
still leaves clues such as writing style and formatting.

### [MassGen](https://github.com/massgen/MassGen) · open-source framework

Multiple agents tackle the whole problem in parallel. They can observe one
another's work, critique it, revise their own answers and vote for a candidate.
An agent can incorporate another's discovery before the final vote.

Watch the order in which ideas appear. If three final answers repeat a claim,
the earlier drafts can reveal whether three agents discovered it independently
or two adopted it from the first.

## Does discussion improve the answer?

Three papers explore different parts of that question. Read them in sequence.

1. [Improving Factuality and Reasoning in Language Models through Multiagent Debate](https://arxiv.org/abs/2305.14325)
   (2023) asked multiple model instances to propose answers and revise them over
   several rounds. The authors reported gains on mathematical reasoning and
   factual tasks. This provides a starting point for studying when agents correct
   one another.
2. [Debate or Vote?](https://arxiv.org/abs/2508.17536) (2025) separated the effect
   of drawing several answers from the effect of discussing them. Across seven
   language benchmarks, majority voting alone accounted for most of the measured
   improvement. A single-answer baseline can make the contribution of debate
   look larger than it is.
3. [When Debate Helps](https://arxiv.org/abs/2610.04686) (2026 preprint) studied
   cases where a correct answer was available but the majority chose incorrectly.
   Holding the initial proposals fixed let the researchers test how evidence
   attached to a particular answer affected selection. They also studied how
   to assemble groups more likely to produce complementary answers.

A useful distinction for reading all three is whether anyone supplied a good
answer and whether the group selected it. Counting only final successes hides
which step failed. The distinction is easiest to measure when a task has a
checkable answer. Literary interpretation and policy choices require separate
criteria for what qualifies as an improvement.

### [Correlated Errors in Large Language Models](https://arxiv.org/abs/2506.07962) · 2025

The authors studied more than 350 models. On one leaderboard dataset, **among
cases where both models were wrong**, the pair gave the same wrong answer about
60% of the time. That denominator matters. The figure describes agreement among
errors, and says nothing by itself about the overall error rate.

Models from different providers also shared mistakes. A useful way to assess
diversity is to ask how often one participant solves cases the others miss.

## Dividing the work

### [Anthropic's multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system) · engineering report

A lead researcher assigns different searches to agents with separate context
windows. They return condensed findings for synthesis. The lead agent's
decomposition determines which sources receive attention and which questions
might go unasked.

Anthropic reports roughly 15 times the token use of ordinary chat in its own
data. This figure uses chat as the baseline. For a fair cost study, also give
a single research agent comparable time, tools and token budget.

### [Building a C compiler with parallel Claudes](https://www.anthropic.com/engineering/building-c-compiler) · engineering report

An especially revealing episode involved compiling the Linux kernel. Multiple
agents encountered the same failure and converged on the same debugging task.
The engineer built a test harness that compiled most files with GCC and a
subset with the experimental compiler. Varying the subset helped isolate
failures and gave agents distinct problems to investigate.

The test harness changed how the team divided its work. This is a useful case
for anyone studying how the design of a test affects coordination.

## Keeping track of work and diagnosing failures

### [Agent2Agent protocol](https://a2a-protocol.org/latest/specification/) · technical specification

A2A describes tasks, lifecycle states, messages, status updates and artifacts.
Its distinction between a task status update and an artifact update is worth
following through an interrupted job. A client might have the latest draft
while still missing the terminal outcome. A protocol defines what can be
communicated. Implementations still need to demonstrate reliable recovery.

### [Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657) · 2025

The MAST researchers analyzed over 1,600 annotated traces across seven frameworks
and described 14 failure modes spanning system design, inter-agent misalignment
and task verification. The taxonomy offers a vocabulary for reviewing a failed
run. Locate the first consequential mistake, then ask which later step could
reasonably have caught it. A single run can contain several different failures.

### [Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) · evaluation guide

This guide discusses repeat trials, executable checks, model graders and human
evaluation. One practical exercise is to inspect the environment after an agent
claims success. If the assignment was to change a reservation, check the saved
reservation. Then inspect the transcript to understand how the result arose.

## Questions worth testing

These are proposed studies. Each needs a stated success criterion before the
results are inspected.

| Question | What to hold fixed or vary | What to record |
|---|---|---|
| Does author identity influence review? | Reuse identical proposals with names shown or hidden. Randomize order and use fresh reviewers. | Rank changes and which evidence reviewers cite. |
| Can a correct minority answer survive? | Start with cases where exactly one proposal is correct. Compare a vote, discussion and a targeted check. | Fraction of those cases that end correctly. Also count initially correct majorities that discussion overturns incorrectly. |
| Does dividing research improve coverage? | Give a lead researcher and independent researchers the same source access, time and total budget. | Distinct verified facts, missed sources, unsupported claims and human review time. |
| Can a new operator reconstruct a decision? | Give someone outside the original session the saved records and two similar drafts. | Whether they identify the accepted version, its authority, its supporting evidence and any remaining dissent. |

For each study, preserve the initial answers, intermediate changes, final output
and independent evaluation. Include unsuccessful runs. Report how often the
situation of interest arose as well as how often the intervention helped.
Recovering nine of ten minority answers has a different practical significance
if those ten cases came from twenty trials or twenty thousand.
