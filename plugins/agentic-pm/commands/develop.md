---
name: agentic-pm:develop
description: Engineer lane. Run the development agent to build a Gate A GO slice on a local branch, behind a switch, with tests, and improve it in rounds against the eval pack. Also runs the next round after a HOLD, ANOTHER-ROUND or CHANGES. Never pushes, merges or deploys.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash, Agent, Skill
user-invocable: true
argument-hint: "[feature-slug]"
---

# Develop

Builds the approved Product Slice on a local branch and hands it to QA with `Verdict: PENDING`.

## Steps

1. **Load the rules.** Load the `operating-rules` skill.

2. **Pick the feature.** Use the slug from the arguments. Else list open features whose next step is `/agentic-pm:develop` (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/check_handoffs.py --stages product/features`) and ask which one.

3. **Check the gate.** `gate-a-decision.md` must say `Decision: GO`, signed by a person, and the checker must pass. If not, say "No code before Gate A says GO" and suggest `/agentic-pm:gate-a <slug>`.

4. **Check where to build.** Read "Systems and code" in `product/team-context.md`. If it names no repository, ask whether the deliverable lives in a repository (and which) or under the feature's `build/` folder. Record the answer there. If the repository has changes outside `product/` that are not committed, say so and stop: they are the user's.

5. **Evals first.** `/agentic-pm:spec` wrote the cases. Do this step only when the slice has a target under "Evals", and `evals/cases.csv` does not exist, or Gate B or the engineers found something wrong.
   - Launch the `agentic-pm:qa-agent` agent to write the cases, or one case for each thing that was wrong.
   - Show the topics with their counts, and three cases. Ask once: "What is missing? Add cases from your own work, without customer data. And your name?" Add theirs to `evals/held-back/new.csv`.
   - Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/eval_pack.py add product/features/<slug> product/features/<slug>/evals/held-back/new.csv --by "<name>"`. Without a name, leave out `--by`.

6. **Run the agent.** Launch the `agentic-pm:development-agent` agent with the slug and the repository. In a new round, say in one line what it will change: the failed results, the points from Gate B, or the engineers' comments.

7. **Improve it.** Only with an eval pack. Follow "Rounds" below.

8. **Show the result.** Start with the eval score: the first round, the last round and the target. Then print the branch and commit, the feature switch, the test counts, known issues, and the checker result.

9. **Next step.** Offer `/agentic-pm:qa <slug>`. The branch stays on this computer.

## Rounds

Never tell development-agent what is in a held-back case.

1. **Run the cases:** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/eval_pack.py run product/features/<slug> <repository> --change "First version"`. After Gate B or the engineers, say what changed instead. Add `--times 3` when a model writes the output.
2. **If outputs wait for a judge,** launch `agentic-pm:qa-agent` to judge them, then run `eval_pack.py mark <feature> <feature>/evals/held-back/marks.csv --by agent`. After the first and the last round, a person grades them too, at least 30 outputs or all of them. Run `eval_pack.py grade <feature>` in the background and give the address. It ends when they press Done. If the person under "Judged by" works on another computer, add `--file` and give the page to send. Add the file that comes back with `eval_pack.py mark <feature> <file> --by "<name>"`.
3. **Show the score** and what fails most. If the target is not met, ask once: "Run up to 3 rounds? Each one makes one change, and undoes it if it does not help."
4. **For each round,** launch `agentic-pm:development-agent` with the slug, the repository and the line that the script printed last. Then run the cases again, with its change in a few words behind `--change`. The script says keep or undo.
5. **Stop** when the script says that the target is met or says stop, or after 3 rounds. If the last round is an undo, development-agent undoes it and the cases run once more, so that the score belongs to the build.
6. **Target not met?** Say what still fails, and ask the Product Lead: more rounds, another target, or less scope? A new target or scope is a change in the slice: `/agentic-pm:spec <slug>`, and Gate A opens again.
