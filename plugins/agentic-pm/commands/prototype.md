---
name: agentic-pm:prototype
description: Product Lead lane. Build a quick prototype for each option and try them on real situations. The user grades the results, which says what good looks like. Then record the chosen option.
allowed-tools: Read, Glob, Grep, Write, Edit, Bash, Agent, Skill
user-invocable: true
argument-hint: "[feature-slug]"
---

# Prototype

Turns the picked feature into quick prototypes, grades from a person, and one chosen option. The grades are the start of the eval pack.

## Steps

1. **Load the rules.** Load the `operating-rules` skill.

2. **Pick the feature.** Use the slug from the arguments. Else list open features at stage `framed` (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/check_handoffs.py --stages product/features`) and ask which one. A Gate A REWORK on the option is at this stage too.

3. **Check the input.** `outcome-contract.md` must exist, pass the checker, and not be a draft. If not, suggest `/agentic-pm:roadmap <slug>`.

4. **Run the agent.** Launch the `agentic-pm:prototype-agent` agent with the slug. It builds the prototypes, tries them on real situations from the evidence, scores the options and proposes one, with `status: draft`. If `option-assessment.md` is already there as a draft, skip this step. But if the user brings results of a user test, run the agent with them.

5. **Let them grade: the first evals.** Skip this if a person graded every result. Say in two lines what the prototypes do, how many results wait, and that their grades are the first evals for the build. Then ask: "How do you want to try them?"
   - **On this computer** (recommended). Run this in the background, and give the address that it prints:
     ```
     python3 ${CLAUDE_PLUGIN_ROOT}/scripts/eval_pack.py grade product/features/<slug>
     ```
     The page opens in their browser. They mark each result pass or fail, say why, and can try their own examples. It saves each grade, and the command ends when they press Done. If the session runs in the cloud, the page cannot open: use the chat.
   - **Here in the chat.** Show one situation at a time: what goes in, and what each option made of it. Ask "Would you accept this? Why?" Write their answers, in their words, to `evals/marks.csv` with the columns `case,option,result,note`. Then run `eval_pack.py mark product/features/<slug> <that file> --by "<name>"`.
   - **Somebody else does this job every day?** Then their grades are worth more. Add `--file` to the first command, and give the page to send. It gives back a file for `mark`.

   Never grade for them. If nobody can grade, ask why. Then the section "What good looks like" has one line: `Not graded: <why> (<name>, <date>)`.

6. **Say what good looks like.** Read the reasons. Write "Good means" (what a good result always does) and "Never" (a mistake that does damage, such as a wrong number that looks right), one sentence each, as close to their words as you can. Show both with the score of each option and ask: "Is this right?" Then fill in the four lines of "What good looks like" in `option-assessment.md`.

7. **Confirm the option.** You ask this, because an agent cannot ask a person. Print the comparison table, the proposed option, each close call and the checker result. If the grades speak against the proposal, say that first. Then ask: "Go with O-n, make it better and grade again, choose another option, or test with users first?"
   - **Go, or another option:** put the answer in the file (`Chosen:` and why). If they choose another option for a reason that no score has, add `Product Lead's call: <their reason> (<name>, <date>)`. If they change an estimate, write "Product Lead" behind it, as in `/agentic-pm:roadmap`. Run the checker again, and set `status: handed-off` only after an answer.
   - **Make it better:** run the agent again with the option, and say "improve it". Then go back to step 5. Only the results that changed need a new grade.
   - **Test with users:** show the people, the tasks and the pass mark from `prototypes/test-plan.md`, and stop. The user runs this command again with the notes.

8. **Next step.** Say how many results they graded, and that these are now the first evals. Offer `/agentic-pm:spec <slug>`: part 2 of the spec, the plan, and the rest of the evals.
