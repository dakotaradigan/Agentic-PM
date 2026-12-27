---
name: eval-pack
description: Use to try prototypes on real situations for a person to grade, and when a Product Slice has a target under "Evals", to write the cases, judge outputs, or improve the build in rounds. Also says how to use Promptfoo, HALO and other eval tools with the cases.
user-invocable: false
---

# Eval pack

An eval pack says what good looks like, in examples that a script can run again and again. It grows in three steps:

1. **Prototype:** a person grades what the prototypes make of 6 to 10 real situations, and says why.
2. **Spec:** those grades become the first cases. The agent adds more, up to 20 to 50, and a target.
3. **Build:** the build gets better in rounds, measured on the cases.

The build needs steps 2 and 3 only when an output is not simply right or wrong for everyone: AI answers, matches, or files from outside. For the rest, one test for each criterion is enough.

`${CLAUDE_PLUGIN_ROOT}/scripts/eval_pack.py` keeps the cases, runs them and decides. Do not count or decide yourself.

## Try the prototypes (prototype-agent)

1. **Write 6 to 10 situations** from the evidence. Cover the normal one, and at least two that are hard: a known problem, or an input that is not complete. Every option gets the same ones. Never copy real customer data: keep the shape, and change the names and numbers.
2. Save them as a CSV with the columns `about,from,input` in `evals/situations.csv`. `from` is a finding (`E-3`). For a page that a person tries by hand, `input` is the task: "Send a request for the Miller household, two accounts".
3. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/eval_pack.py try <feature> <that file>`. It runs each prototype on each situation and writes `evals/prototype.csv`. Look at the results. A crash because of your own mistake is not a result: fix it and run it again.

Do not make a prototype fit the situations. A result that fails is worth more than one that you hid: the person says why, and the build learns from it. After a change, run `try <feature>` again. Only the results that changed lose their grade.

## Write the cases (qa-agent)

1. **Start with the graded results** in `evals/prototype.csv`. Each graded situation becomes a case. `from` starts with its ID, such as `P-3, E-3`. The person's reason says what to check: "0 looks like a real cost basis" becomes a check that the position is listed for review. These cases are never held back, because the agent that builds knows them.
2. **List the topics.** Read the findings, the slice ("Good means" and "Never"), the known problems and the edge cases. Each topic is one way in which the input or the user differs, such as "missing cost basis". Do not start with cases: they would all look the same.
3. **Write 2 to 5 cases for each topic,** 20 to 50 in all. Give at least one case to each main finding. Mix easy, normal and difficult ones, as in real use. Include inputs that the feature must refuse.
4. **Say where each case comes from** in `from`: a graded situation (`P-3`), a finding (`E-3`), a person or a role, a failure (`round 2`, `Gate B`), or `made up`. Prefer real situations. Never copy real customer data: keep the shape, and change the names and numbers.
5. **Choose the strictest check that is fair.** `is` for one right output, `contains` and `not` for parts of it, one on each line. Use `judge` only when a person has to read it. Then `expected` says what a good output does, so that two people would give the same mark.
6. **Set `must pass` to `yes`** for each case under "Never" in the slice, and for no other.

Write a CSV with the columns `about,from,input,check,expected,must pass` to `evals/held-back/new.csv`. The script gives the IDs and holds back one case in three.

## Held-back cases

The agent that builds never sees them. They show if a change helps in general, or only fits the known cases. So:

- development-agent does not open `evals/held-back/`. A hook stops it.
- Whoever sees them does not tell development-agent what is in them. Not the input, and not the reason why one fails.
- When a held-back case fails, add new cases about its topic. Do not move it.

## Judge outputs (qa-agent)

Read each output with the result `open` in the newest `results-<n>.csv` and `held-back/results-<n>.csv`. Mark it `pass` or `fail`. There is no "almost". Compare it with `expected` and "Good means", and with nothing else.

Write `evals/held-back/marks.csv` with the columns `case,result,failure,note`. `failure` is a short name for what went wrong, such as "leaves out a position". Use the same name for the same problem: the script counts them, and the biggest one is the next change.

Your marks are a first pass. The person under "Judged by" reads the outputs too, and their mark wins. If the two differ on more than one in ten, change how `expected` is written, not the person's mark.

## Improve in rounds (development-agent)

- **One change in each round,** aimed at the failure that the script names. With two changes, nobody knows which one helped.
- **Fix the cause.** Never write code that knows a case, its ID or its exact input.
- **Read the failed outputs** in `evals/results-<n>.csv` before you change something. Say in one line what you expect to get better.
- **Undo means undo.** When the script says so, run the `git revert` that it prints, before the next change.
- A model that writes the output does not always write the same. The cases then run three times (`--times 3`), and a case passes only when it passes each time.

`Keep` needs more known cases that pass, no fall in the held-back score, and no new failure in a case that must always pass. After three rounds with no gain, stop. A person decides what is next.

## Run one case (development-agent)

The prototype has such a command in its `README.md`. The build needs its own, and it prints a result in the same form, so that a person can compare them. Add a small command to the repository's tests that takes the input as its last argument and prints what the user would get. No debug text. Use the feature's real code, with the switch on. Write the command behind `- Run a case:` in `delivery-evidence.md`, for example `python3 -m tests.run_case`.

## Other tools

Use them when the team has them, or asks. None is needed.

- **Promptfoo:** `eval_pack.py promptfoo <feature> <repository>` writes a config with the known cases, and prints the command. Its web view helps to compare outputs side by side.
- **HALO** reads the traces of an agent and says what fails often. It needs OpenTelemetry traces as JSONL and an API key: `pip install halo-engine`, then `halo traces.jsonl -p "Find the errors that come back"`. It sends the traces to a model provider, so give it only runs on made-up cases. Each finding is one idea for a round.
- **evals-skills** (`ai-evals-course/evals-skills`) goes deeper: error analysis, and a judge that is checked against people. The team lists it for `qa` with `/agentic-pm:setup`.
- **Datadog** and other monitoring tools show failures after the go-live. Each one is a new case.
