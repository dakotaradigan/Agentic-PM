---
name: agentic-pm:spec
description: Architect lane. Run the spec & design agent to turn the chosen option into the Product Slice, and the graded results into an eval pack, ready for Gate A. Also starts from a spec that is ready, or from a small change in words.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash, Agent, Skill
user-invocable: true
argument-hint: "[feature-slug] [spec file, link or small change]"
---

# Spec

Writes the Product Slice, part 2 of the spec: Epic, stories traced to KPIs and evidence, acceptance criteria, design, NFRs. Part 1, the goal, is the Outcome Contract. Then it writes the evals, so that the build starts with them.

## Steps

1. **Load the rules.** Load the `operating-rules` skill.

2. **Pick the feature.** If the user brings a spec (a file or a link) or a small change in words, and the feature has no Evidence Pack, Outcome Contract or Option Assessment, go to "Short path" below. Else use the slug from the arguments. Else list open features at stage `compared` (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/check_handoffs.py --stages product/features`) and ask which one. A Gate A REWORK on the slice is at this stage too.

3. **Check the input.** `option-assessment.md` must exist, record `Chosen: O-n`, pass the checker, and not be a draft. If not, suggest `/agentic-pm:prototype <slug>`. Skip this check for a slice with the section `## Short path`.

4. **Run the agent.** Launch the `agentic-pm:spec-design-agent` agent with the slug. If the slice is there and only its cases are missing, skip this step.

5. **Write the evals.** Only when the slice has a target under "Evals", and `evals/cases.csv` does not exist or the target changed. Launch the `agentic-pm:qa-agent` agent to write the cases: from the graded results first, then from the evidence. Then run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/eval_pack.py add product/features/<slug> product/features/<slug>/evals/held-back/new.csv`.

6. **Show the result.** On the short path, start with what the agent had to assume because the source does not say it, and ask about that. Print the Epic, the story list (ID, title, KPI), the design decisions, the evals (what good means, the target, the topics with the number of cases, and three cases), the rollout (who first, what stops it, when to judge), and the checker result.

7. **Confirm the evals and the cost.** You ask this, because an agent cannot ask a person. For the evals, ask: "What is missing? Add cases from your own work, without customer data. And your name?" Add theirs with the same `add` command and `--by "<name>"`. For the cost, show the estimate, and say if it differs from the one that the option was scored with. Ask: "Does someone who knows the code agree with this? Give the name, or the number that you would use." Write the name and the date behind `Confirmed by:`. If nobody can say it now, leave "nobody yet": Gate A shows that. If a band changes, change the row and the score of the chosen option in `option-assessment.md` too. Run the checker again. A `CLOSE_CALL` now means that the cost opened the choice again. Then ask the Product Lead: keep the option (add `Product Lead's call: <why> (<name>, <date>)`), or go back to `/agentic-pm:prototype <slug>`?

8. **Next step.** Offer `/agentic-pm:gate-a <slug>` for the Product Lead.

## Short path

For a spec that is ready, or a small change that the Product Lead already decided. It skips research, the backlog and the options. Gate A, the build, QA and Gate B stay.

1. **Take it in.** Choose a short slug. If `product/` does not exist, create `product/features/`, `product/funnel.md` from `${CLAUDE_PLUGIN_ROOT}/references/funnel-state-template.md` and `product/team-context.md` from `${CLAUDE_PLUGIN_ROOT}/references/team-context.md`. For a file or a link, run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/sources.py product/features/<slug> <file or link>`: it gives the path that the agent can read. Save words from the chat exactly as they are in `product/features/<slug>/sources/request.md`.

2. **Ask for what is missing,** in one message:
   - Why does this need no research, backlog or options? And your name?
   - What should get better, from which number to which, by when? If nobody knows today's number, "unknown" is fine.
   - What must not get worse?

   Add the answers to `sources/request.md` in their words. If nothing says why users need it, say so once and offer `/agentic-pm:research <slug>`. Their choice counts.

3. **Go on with step 4.** Tell the agent that this is the short path, and give it the paths and the reason with the name.
