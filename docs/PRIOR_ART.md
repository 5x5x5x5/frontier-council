# How AI agents work together

**Three agents answer a question. Two are wrong. What happens next?**

That depends on who gets to see the answers, who decides, and whether anyone can check the disputed claim. Here are five systems that handle those jobs differently.

| System | How agents interact | How the work comes together |
|---|---|---|
| [LLM Council](#llm-council) | Answer independently, then rank anonymous responses | A chairman model writes the final answer |
| [MassGen](#massgen) | Work on the whole problem in parallel, inspect and revise one another’s ideas | Agents vote on a candidate |
| [Frontier Council](#frontier-council) | Submit proposals and critiques in separate blind rounds | A human chooses a direction and decides what to accept |
| [Anthropic Research](#anthropic-research) | A lead agent assigns different searches to researchers | The lead integrates their findings |
| [Parallel C compiler](#parallel-c-compiler) | Coding agents take on tasks in a shared repository | Integration tests expose failures across the combined work |

**Jump to** [Research findings](#what-the-research-found) · [Experiments to try](#experiments-to-try) · [Longer essay](ESSAY.md)

## Five approaches worth studying

### LLM Council

**What happens when the reviewer can’t see who wrote the answer?**

[Andrej Karpathy’s prototype](https://github.com/karpathy/llm-council) collects several answers, strips the model names from the review copies, and asks each model to rank the responses. A chairman model sees the answers and rankings and writes a synthesis.

**What to watch** — A low-ranked answer might contain the only correct explanation of a particular detail. Check whether that detail survives the chairman’s rewrite. The ranking alone won’t tell you.

### MassGen

**An agent can lose the vote and still contribute the winning idea.**

In [MassGen](https://github.com/massgen/MassGen), each agent tackles the full problem. Agents can inspect one another’s work, borrow discoveries, challenge mistakes and revise before voting.

**What to watch** — Trace a decisive claim back to its first appearance. Three agents might independently discover it, or one agent might persuade the other two. The final vote looks identical in both cases.

### Frontier Council

**What happens to an objection after the author revises the work?**

[Frontier Council](COUNCIL.md) reveals proposals together, then does the same for critiques. In a reviewed document task, a human selects the writer. The other peers review a specific revision. The operator can record an objection, the proposed test and the outcome.

In the [scripted museum example](index.html#record), one reviewer approves the arithmetic behind 1,200 festival entries. Another asks whether repeat visits make the individual visitor count unknowable. The first reviewer has to read and approve the new wording too.

**What to watch** — The archive shows which wording each reviewer approved. The script supplied the objection. Whether live agents would raise it remains untested.

### Anthropic Research

**The lead agent’s first decision determines what the team may never see.**

[Anthropic’s research system](https://www.anthropic.com/engineering/multi-agent-research-system) assigns different searches to agents with separate context windows. Each returns condensed findings to a lead researcher.

Imagine a team reviewing a transit plan. One agent studies the budget, another checks ridership, and a third investigates construction costs. Who read the public comments?

**What to watch** — Inspect the assignments for missing perspectives before judging the final report. A polished synthesis can hide a gap in the original division of labor.

### Parallel C compiler

**Changing the test changed how the agents divided the work.**

During [Anthropic’s compiler experiment](https://www.anthropic.com/engineering/building-c-compiler), several agents hit the same failure while compiling the Linux kernel. They gravitated toward the same debugging job.

The engineer used GCC to compile most of the kernel and assigned a subset of files to the experimental compiler. Varying that subset helped isolate failures. Agents could now investigate different suspects in parallel.

**What to watch** — When several agents keep duplicating work, check whether the test gives them enough information to pursue different leads.

## What the research found

### 1. Debate can get credit for work a vote already did

A [2023 study](https://arxiv.org/abs/2305.14325) reported gains on reasoning and factual tasks after agents exchanged and revised answers. A [2025 study across seven language benchmarks](https://arxiv.org/abs/2508.17536) found that **majority voting alone explained most of the improvement** in its experiments.

Both findings can hold. If two agents start out right and persuade the third, the discussion improves one agent’s answer. The group would have given the same answer before the discussion.

**Design implication** — Save the initial answers and score the vote before the first critique.

### 2. Different providers can share the same blind spot

[Researchers studying more than 350 models](https://arxiv.org/abs/2506.07962) found that on one leaderboard dataset, **when both models in a pair were wrong, they gave the same wrong answer about 60% of the time**. The figure measures agreement among errors. It says nothing by itself about overall accuracy.

**Design implication** — When choosing a second model, check how often it solves problems the first one misses.

### 3. Finding a good answer and recognizing it are separate problems

The [2026 preprint *When Debate Helps*](https://arxiv.org/abs/2610.04686) held candidate answers fixed and varied the verification evidence attached to them. That changed which answers the group selected.

| What happened? | What to investigate next |
|---|---|
| Nobody proposed a correct answer | Missing evidence, search strategy or model coverage |
| One agent was right and the group rejected it | How reviewers tested the minority claim |
| Most agents were right until discussion began | Which argument displaced the correct answer and why |

**Design implication** — Count how often debate rescues a wrong majority and how often it overturns a correct one. An average score can hide both effects.

### 4. Coordination failures can look like reasoning failures

The [MAST study](https://arxiv.org/abs/2503.13657) examined more than 1,600 annotated traces across seven frameworks. It identified 14 failure modes spanning system design, coordination and verification.

Suppose a team publishes an outdated draft. Did reviewers approve the wrong wording? Did the publisher pick up the wrong revision? Did a client receive a draft and mistake delivery for completion?

The [Agent2Agent protocol](https://a2a-protocol.org/latest/specification/) separates task status updates from artifact updates. [Anthropic’s evaluation guide](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) explains how to check the actual outcome and inspect the transcript to diagnose errors.

**Design implication** — Compare the published artifact with the approved version before changing the reviewer prompt.

### 5. The cost comparison depends on the baseline

Anthropic reported roughly **15 times the token use of ordinary chat** for its [multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system). That figure describes one deployment. It leaves open how much a single research agent could accomplish with comparable resources.

**Design implication** — Give both approaches the same tools and budget. Track human review time alongside model usage.

## Experiments to try

| Question | Smallest useful test | Measure |
|---|---|---|
| Does identity sway reviewers? | Show fresh reviewers identical answers in shuffled order, with names visible or hidden | Rank changes and evidence cited |
| When does a minority view survive? | Reuse the same starting answers for a vote, a debate and a source check | Correct minority answers recovered and correct majorities lost |
| Does dividing research improve coverage? | Give a team and a single researcher equal budgets and sources | Verified facts, missed sources and unsupported claims |
| Can someone reconstruct the decision? | Give a new operator two similar drafts and the records, without the conversation | Whether they identify the accepted text, authority, evidence and remaining dissent |

These are proposed experiments. The systems above tackle different tasks, and the studies use different baselines. A result on a benchmark with one correct answer may tell you little about how readers will respond to a revised novel.

*Sources reviewed December 17, 2026. For the narrative version, read [What Happens When AI Agents Work Together?](ESSAY.md).*
