# What Happens When AI Agents Work Together?

A museum director wants a number for the annual report. The festival gate recorded
700 entries on Saturday and 500 on Sunday. How many people came?

Two AI agents say 1,200. A third asks, “What if I went both days?”

You could settle this with a vote. You could give the agents another round to
argue. Or you could look at what the gate actually recorded.

In this fictional case, the gate counted every entry, including repeat visits,
and collected no visitor IDs. The museum can report 1,200 entries. It has no way
to tell how many different people came.

The third agent contributed a question. **What happens to that question after
the other two agents have agreed?** Some of the most interesting experiments in
AI collaboration turn on how the group handles that moment.

## Is debate better than voting?

In a [2023 study of multiagent debate](https://arxiv.org/abs/2305.14325),
researchers gave several instances of a language model the same problem. Each
produced an answer, read what the others had written, and had a chance to revise.
After several rounds, the researchers saw improvements on mathematical reasoning
and factual tasks.

It's easy to imagine why. One agent makes an arithmetic mistake. Another shows
its work. The first corrects the error. A transcript of that exchange would be
pretty persuasive.

Now suppose the other two agents already had the right answer. A vote before
anyone spoke would have produced exactly the same result.

That was the question behind [*Debate or Vote?*](https://arxiv.org/abs/2508.17536)
in 2025. Across seven language benchmarks, the authors found that majority voting
alone accounted for most of the improvement commonly attributed to debate.

There's a simple way to see the difference in your own experiments. Save the
initial answers. Score the result of a vote, then let the agents debate and score
the result again. Look closely at the cases where the outcome changed, **in both
directions**. How often did discussion rescue a wrong majority? How often did it
talk a right majority out of its answer?

## Do different models make independent mistakes?

Imagine asking three people for directions in an unfamiliar city. They all
recommend the same bridge. Then you discover they're all looking at yesterday's
map, printed before the bridge closed.

AI models can agree on mistakes even when they come from different companies.
The authors of [*Correlated Errors in Large Language Models*](https://arxiv.org/abs/2506.07962)
studied more than 350 models. On one leaderboard dataset, **when both models in
a pair were wrong, they gave the same wrong answer about 60% of the time**.

That figure tells us how often the errors matched. It doesn't tell us how
frequently either model was wrong in the first place. The researchers also
observed correlated errors among highly capable models with different
architectures and providers.

There's a second way agreement can arise. In [MassGen](https://github.com/massgen/MassGen),
agents tackle the same problem in parallel. They can see one another's work,
criticize it, borrow discoveries, revise their answers and eventually vote.
That makes it possible for a useful discovery to spread quickly. A convincing
mistake can travel by the same route.

If three final reports cite the same surprising fact, look for its first
appearance. Did three agents find it in separate sources? Did all three read
the same source? Did one agent introduce it and the others adopt it? Those
histories give you different reasons to trust the claim.

## What happens when the minority is right?

Consider three ways of handling the museum question. The first two are thought
experiments based on published designs. The third was run with scripted agents.

**[Andrej Karpathy's LLM Council](https://github.com/karpathy/llm-council)**
collects independent answers, hides their authors' names and asks the models to
rank the responses. A designated chairman then writes a synthesis. Imagine the
answer about repeat visits came last because it failed to give the director a
number. Would the chairman still pick up its strongest point? You could find
out by reading the rankings alongside the synthesis.

**[MassGen](https://github.com/massgen/MassGen)** gives the other agents a
chance to incorporate the objection into their own answers before voting.
The agent that spotted the problem could lose the vote while its observation
appears in every final proposal. Counting which agent won would miss the most
interesting part of the exchange.

**[Frontier Council](COUNCIL.md)** collects proposals and critiques in separate
blind rounds. A human chooses who drafts the result. In the [scripted museum
case](index.html#record), the first draft said the festival recorded 1,200
entries. One reviewer approved the arithmetic. The other asked the writer to
explain why individual attendance was unknown. Both reviewers checked the
second draft, and the editor accepted it with that explanation included.

The script supplied the objection and the reviews. The run demonstrates how
the software preserves a disagreement through revision. Whether live agents
would spot the problem, press the objection or improve the report remains an
open question.

A 2026 preprint, [*When Debate Helps*](https://arxiv.org/abs/2610.04686),
separates two abilities that are easy to confuse. Can someone in the group
produce a correct answer? Can the group recognize it when most members prefer
another answer? The researchers held the candidate answers fixed and varied
the verification evidence attached to them. That evidence changed which
answers the system selected.

This suggests a particularly informative test. Give several groups the same
three initial answers, including one correct minority answer. Give some groups
more discussion time and others access to the relevant source. In the museum
case, that source is the gate's counting instructions.

## Can agents tell when everyone is wrong?

Suppose all three agents initially say 1,200 people. Nobody raises the
possibility of repeat visits. Is there anything in the process that would
still catch the mistake?

Software engineers sometimes have a luxury here. They can run the result.
Even then, someone has to design a test that exposes the problem.

In Anthropic's [experiment building a C compiler with parallel agents](https://www.anthropic.com/engineering/building-c-compiler),
several agents trying to compile the Linux kernel ran into the same failure
and gravitated toward the same debugging job. The engineer changed the test.
An established compiler, GCC, compiled most of the kernel. The experimental
compiler handled a subset of files. Changing which files went into that subset
helped isolate failures.

The clever part was that the test also changed how the agents worked together.
They could now investigate different suspects in parallel.

For a less technical example, imagine an agent says it changed your train
reservation. Three reviewers read its explanation and agree that it followed
the right steps. What date is on the ticket? Anthropic's
[guide to evaluating agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)
explains how to check the resulting state of the world and use the transcript
to investigate what happened along the way.

Sometimes the hard part is reconstructing what the group actually finished.
The [Agent2Agent protocol](https://a2a-protocol.org/latest/specification/)
distinguishes updates about a task's status from updates to the work it
produces. Imagine losing the connection just after receiving a draft. You
have the document. You still need to establish whether review finished and
which version was accepted.

Those are different failure modes. In [*Why Do Multi-Agent LLM Systems Fail?*](https://arxiv.org/abs/2503.13657),
researchers examined more than 1,600 annotated traces across seven frameworks.
They identified 14 failure modes involving system design, coordination between
agents and verification. A useful way to read a failed run is to mark two
moments. Where did the first consequential error enter? Where was the last
reasonable chance to catch it?

## When is collaboration worth the cost?

A team researching a city's transport plan might split up the work. One agent
reads the budget, another checks ridership data and a third studies public
comments. Giving all three agents the budget to debate could leave two
important sources untouched.

[Anthropic's multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
uses a lead researcher to divide a question into searches. Other agents explore
those searches separately and return condensed findings. The lead has considerable
influence over what the group discovers. If nobody gets assigned the public
comments, the final report may never mention a neighborhood's objections.

Anthropic reported that its multi-agent systems used **about 15 times as many
tokens as ordinary chat** in its own data. That's a useful indication of scale.
It leaves a budget question unanswered. What could one research agent accomplish
with the same tools, time and token allowance?

The answer will depend on the work. A compiler can face thousands of executable
checks. A claim about suspense in a novel may need fresh readers who see
different versions without knowing which one the writers prefer. A benchmark
with a single correct answer can tell us little about that reading experience.

## Four experiments worth running

These studies remain open questions. Decide what counts as success
before reading the outputs. Keep the initial drafts, failed attempts and final
answers. Record elapsed time, model usage and human review time separately.

| Question | Experiment | What to measure |
|---|---|---|
| Does a name sway a reviewer? | Give fresh reviewers identical proposals in random order. Show author names to half the reviewers. | Changes in ranking and which evidence reviewers cite. |
| Can the group recover a minority insight? | Reuse the same starting answers for a vote, a debate and a source check. | Correct minority answers recovered and correct majorities overturned in error. |
| Does dividing research improve coverage? | Give a team and a single researcher the same budget, tools and source access. | Distinct verified facts, missed sources and unsupported claims. |
| Can someone reconstruct the decision? | Give a new operator the saved records and two similar drafts, without the original conversation. | Whether they identify the accepted wording, who authorized it, what evidence mattered and what remained disputed. |

Report how often the opportunity to help arose. Recovering nine of ten minority
answers means something very different if those ten cases came from twenty
trials or twenty thousand.

And keep an eye out for contributions that never appear as a winning answer.
In the opening example, it was a question. “What if I went both days?”

*Sources reviewed December 17, 2026.*
