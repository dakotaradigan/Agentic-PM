#!/usr/bin/env python3
"""The eval pack of a feature: what a person graded, the cases, their results and the improvement rounds.

    eval_pack.py try FEATURE [SITUATIONS.csv]             Run each prototype on each situation (about, from, input)
    eval_pack.py grade FEATURE [--file]                   Open the page where a person grades results. --file: a page to send
    eval_pack.py mark FEATURE MARKS.csv --by NAME         Add grades from a file (case, option, result, note)
    eval_pack.py add FEATURE NEW_CASES.csv --by NAME      Add cases and hold back one in three
    eval_pack.py run FEATURE [REPOSITORY] --change TEXT   Run every case on the build, then say: keep or undo
    eval_pack.py promptfoo FEATURE [REPOSITORY]           Write a Promptfoo config with the known cases

FEATURE is product/features/<feature-slug>. Its evals/ folder holds:

    prototype.csv         the results of the prototypes, with the grades of a person (grading.py)
    cases.csv             the known cases: the development agent sees them
    held-back/cases.csv   the held-back cases: it never sees them
    results-<n>.csv       round n, and the same file in held-back/
    rounds.md             the log

A case has these columns:

    id          given by `add`
    about       the topic, for example "missing cost basis"
    from        a graded situation (P-2), a finding (E-3), a person, "round 2", or "made up"
    input       what the feature gets
    check       is, contains, not or judge
    expected    the output; one part on each line for contains and not; for judge, what a good output does
    must pass   yes for a case that may never fail

`run` starts the command behind "- Run a case:" in delivery-evidence.md once for each
case, with the input as the next argument. What the command prints is the output.
"""

import argparse
import csv
import json
import re
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import check_handoffs as ch  # it imports this module too, so use ch only inside functions
import grading  # the same

CASE = ["id", "about", "from", "input", "check", "expected", "must pass"]
RESULT = ["case", "result", "by", "failure", "note", "agent", "output"]
CHECKS = ("is", "contains", "not", "judge")
HELD = "held-back"
HOLD_BACK_ONE_IN = 3
MAY_FALL = 0.05  # a held-back score that falls by more than this is not chance
STOP_AFTER = 3  # rounds in a row with no gain
SECONDS = 120  # for one case
GRADED = re.compile(r"\bP-\d+\b")
AT_ONCE = 4
SECTION, OLD_SECTION, OLD_FOLDER = "Evals", "Test set", "test-set"  # the names before 3.0.0-beta.2


class Problem(Exception):
    pass


# ---------------------------------------------------------------- files


def read_csv(path):
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(f)]


def write_csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, columns, extrasaction="ignore", restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def folder(feature, held):
    old = Path(feature) / OLD_FOLDER
    return (old if old.is_dir() else Path(feature) / "evals") / (HELD if held else "")


def cases(feature, held):
    return read_csv(folder(feature, held) / "cases.csv")


def results(feature, held, n):
    return {row["case"]: row for row in read_csv(folder(feature, held) / f"results-{n}.csv")}


def log_path(feature):
    return folder(feature, False) / "rounds.md"


def rounds(feature):
    """The log as dicts: Round, Change, Known cases, Held-back cases, Decision, Commit."""
    if not log_path(feature).is_file():
        return []
    header, rows = ch.parse_table(ch.section(ch.read(log_path(feature)), "Rounds"))
    return [dict(zip(header, row)) for row in rows]


def section_of(text):
    """The name that this slice uses for its evals."""
    return SECTION if ch.section(text, SECTION) else OLD_SECTION


def slice_field(feature, label):
    path = Path(feature) / "product-slice.md"
    text = ch.read(path) if path.is_file() else ""
    return ch.field(text, section_of(text), label)


def target(feature):
    """The share of cases that must pass, such as 0.9. None when the feature needs no eval pack."""
    match = re.search(r"(\d+(?:\.\d+)?)\s*%", slice_field(feature, "Target"))
    return float(match.group(1)) / 100 if match else None


def write_log(feature, rows, checked_by=None):
    known, held = cases(feature, False), cases(feature, True)
    everything = known + held
    made_up = sum(c["from"].lower().startswith("made up") for c in everything)
    must = sum(is_must(c) for c in everything)
    old = ch.read(log_path(feature)) if log_path(feature).is_file() else ""
    graded = grading.grades(grading.rows_of(feature))
    checked = checked_by or (re.findall(r"^- Checked by: (.*)$", old, re.M) or ["nobody yet"])[0]
    lines = [
        f"# Eval pack: {Path(feature).name}", "",
        f"- Cases: {len(everything)}. {len(everything) - made_up} come from people and research, {made_up} are made up.",
        f"- Held back: {len(held)}. The development agent sees only the other {len(known)}.",
        f"- Target: {target(feature) or 0:.0%} of the known cases and of the held-back cases. {must} cases must always pass.",
        f"- Checked by: {checked}",
        *([f"- The prototypes, graded by a person: {graded} results are good."] if graded else []),
        f"- Outputs of the build, graded by a person: {read_by_people(feature, rows)}", "",
        "## Rounds", "",
        "| Round | Change | Known cases | Held-back cases | Decision | Commit |",
        "|-------|--------|-------------|-----------------|----------|--------|",
    ]
    lines += ["| " + " | ".join(row[c].replace("|", "\\|") for c in ("Round", "Change", "Known cases", "Held-back cases", "Decision", "Commit")) + " |" for row in rows]
    log_path(feature).parent.mkdir(parents=True, exist_ok=True)
    log_path(feature).write_text("\n".join(lines) + "\n", encoding="utf-8")


def human_marks(feature, rows):
    """The marks that people gave, in any round. An output that did not change counts once."""
    everything = [r for row in rows for held in (False, True) for r in results(feature, held, row["Round"]).values()]
    return list({(r["case"], r["output"]): r for r in everything if r["by"] not in ("", "check", "agent")}.values())


def read_by_people(feature, rows):
    if not any(c["check"] == "judge" for held in (False, True) for c in cases(feature, held)):
        return "n/a: a script can check every case"
    read = human_marks(feature, rows)
    both = [r for r in read if r["agent"]]
    agrees = f". The agent gave the same mark on {sum(r['agent'] == r['result'] for r in both)} of {len(both)}" if both else ""
    return f"{len(read)}{' (' + ', '.join(sorted({r['by'] for r in read})) + ')' if read else ''}{agrees}"


# ---------------------------------------------------------------- cases


def is_must(case):
    return case.get("must pass", "").lower() == "yes"


def case_problems(rows):
    seen = set()
    for n, case in enumerate(rows, start=2):
        name = case.get("id") or f"line {n}"
        missing = [c for c in CASE[1:6] if not case.get(c) and c != "input"]
        if missing:
            yield f"{name} has no {', '.join(missing)}."
        elif case["check"] not in CHECKS:
            yield f"{name}: check is '{case['check']}'. Use {', '.join(CHECKS)}."
        if case.get("id") in seen:
            yield f"{name} is there twice."
        seen.add(case.get("id") or name)


def add(feature, path, by=None):
    """Give each new case an ID. Hold back every third one, spread over the topics."""
    new = read_csv(Path(path))
    if not new:
        raise Problem(f"{path} has no cases.")
    problems = list(case_problems([{**c, "id": ""} for c in new]))
    if problems:
        raise Problem("\n".join(problems))
    old = {held: cases(feature, held) for held in (False, True)}
    have = {(c["input"], c["check"], c["expected"]) for rows in old.values() for c in rows}
    new = [c for c in new if (c["input"], c["check"], c["expected"]) not in have]
    last = max((int(c["id"].partition("-")[2]) for rows in old.values() for c in rows), default=0)
    for n, case in enumerate(new, start=last + 1):
        case["id"] = f"C-{n:02d}"
    # By topic, so that both parts test the same things. The agent that writes the cases does not choose.
    # The agent that builds can see the graded situations (P-1), so these are always known.
    old[False] += [c for c in new if GRADED.search(c["from"])]
    for n, case in enumerate(sorted((c for c in new if not GRADED.search(c["from"])), key=lambda c: (c["about"].lower(), c["id"])), start=1):
        old[n % HOLD_BACK_ONE_IN == 0].append(case)
    for held, rows in old.items():
        write_csv(folder(feature, held) / "cases.csv", CASE, sorted(rows, key=lambda c: c["id"]))
    write_log(feature, rounds(feature), by)
    print(f"{len(new)} new cases. Known: {len(old[False])}. Held back: {len(old[True])}.")


# ---------------------------------------------------------------- one round


def one_line(text):
    return " ".join(text.split())


def judge(case, output):
    """Return (result, note) for one output."""
    kind, out = case["check"], one_line(output)
    parts = [one_line(line) for line in case["expected"].splitlines() if line.strip()]
    if kind == "judge":
        return "open", ""
    if kind == "is":
        return ("pass", "") if out == one_line(case["expected"]) else ("fail", "the output is not what was expected")
    wrong = [p for p in parts if (p in out) == (kind == "not")]
    words = "should not be in the output" if kind == "not" else "is not in the output"
    return ("fail", f"'{wrong[0]}' {words}") if wrong else ("pass", "")


def run_case(command, where, case, times):
    """Run one case. It passes only when it passes every time."""
    outputs, answers = [], []
    for _ in range(times):
        try:
            done = subprocess.run([*command, case["input"]], cwd=where, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=SECONDS)
        except subprocess.TimeoutExpired:
            outputs.append("")
            answers.append(("fail", f"no output after {SECONDS} seconds"))
            continue
        outputs.append(done.stdout.strip())
        answers.append(judge(case, done.stdout) if done.returncode == 0 else ("fail", "it crashed: " + (done.stderr.strip().splitlines() or ["no message"])[-1]))
    failed = [a for a in answers if a[0] == "fail"]
    result, note = failed[0] if failed else answers[0]
    if failed and len(failed) < times:
        note = f"failed {len(failed)} of {times} times: {note}"
    return {"case": case["id"], "result": result, "by": "" if result == "open" else "check", "failure": case["about"] if failed else "",
            "note": note, "output": "\n---\n".join(dict.fromkeys(outputs))}


def keep_marks(feature, held, n, new):
    """An output that a person or the agent already marked, and that did not change, keeps its mark."""
    for earlier in range(n - 1, -1, -1):
        for name, old in results(feature, held, earlier).items():
            row = new.get(name)
            if row and row["result"] == "open" and old["result"] != "open" and old["by"] != "check" and old["output"] == row["output"]:
                row.update(old)


def place(feature, repo):
    """Where the build is: (command, folder, commit, tree)."""
    import pack_handoff

    path = Path(feature) / "delivery-evidence.md"
    evidence = ch.read(path) if path.is_file() else ""
    command = ch.field(evidence, "Build", "Run a case").strip("`")
    if not command or command.lower().startswith("n/a"):
        raise Problem("delivery-evidence.md has no command behind '- Run a case:' in Build.")
    if ch.field(evidence, "Build", "Branch").lower().startswith("n/a"):
        commit = ch.field(evidence, "Build", "Commit")
        return shlex.split(command), Path(feature) / "build", commit, None
    if repo is None:
        raise Problem("The build is on a branch. Name its repository.")
    try:
        if pack_handoff.uncommitted(repo, feature):
            raise Problem("Some changes are not committed. Commit them first, so that the score belongs to one commit.")
        commit, tree = (pack_handoff.git(repo, "rev-parse", ref) for ref in ("HEAD", "HEAD^{tree}"))
    except pack_handoff.NotReady as why:
        raise Problem(str(why))
    return shlex.split(command), Path(repo), commit[:10], tree


def score(part):
    return sum(r["result"] == "pass" for r in part.values()), len(part)


def failing(feature, n, held=(False, True)):
    """The cases that fail in round n: (case, result) pairs, the ones that must always pass first."""
    pairs = [(c, results(feature, h, n).get(c["id"])) for h in held for c in cases(feature, h)]
    return sorted([(c, r) for c, r in pairs if r and r["result"] == "fail"], key=lambda p: not is_must(p[0]))


def best_round(rows):
    """The newest round whose build we kept."""
    return next((r for r in reversed(rows) if not r["Decision"].startswith(("Undo", "Open"))), None)


def decide(feature, n, best, same_build):
    """Keep a change only if it helps, breaks no case that must pass, and does not only fit the known cases."""
    now = {held: results(feature, held, n) for held in (False, True)}
    waiting = sum(r["result"] == "open" for part in now.values() for r in part.values())
    if waiting:
        return f"Open: {waiting} outputs to judge" + (" (same build)" if same_build else "")
    if best is None:
        return "Baseline"
    if same_build:
        return f"Same build as round {best['Round']}"
    old = {held: results(feature, held, best["Round"]) for held in (False, True)}
    lost = [c["id"] for held in (False, True) for c in cases(feature, held) if is_must(c)
            and old[held].get(c["id"], {}).get("result") == "pass" and now[held].get(c["id"], {}).get("result") != "pass"]
    if lost:
        return "Undo: a case that must always pass fails"
    shared = now[True].keys() & old[True].keys()
    was, is_now = (sum(part[True][c]["result"] == "pass" for c in shared) for part in (old, now))
    if shared and (was - is_now) / len(shared) > MAY_FALL:
        return "Undo: the held-back cases got worse"
    still = {c["id"] for c in cases(feature, False)}
    if score(now[False])[0] <= sum(r["result"] == "pass" for name, r in old[False].items() if name in still):
        return "Undo: no gain"
    return "Keep"


def refresh(feature, rows, same_build):
    """Write the scores and the decision of the last round into the log."""
    last = rows[-1]
    for column, held in (("Known cases", False), ("Held-back cases", True)):
        last[column] = "{} of {}".format(*score(results(feature, held, last["Round"])))
    last["Decision"] = decide(feature, int(last["Round"]), best_round(rows[:-1]), same_build)
    write_log(feature, rows)


def run(feature, repo, change, times):
    if not cases(feature, False):
        raise Problem("There are no cases. Add them first.")
    command, where, commit, tree = place(feature, repo)
    rows = rounds(feature)
    n = len(rows)
    for held in (False, True):
        with ThreadPoolExecutor(AT_ONCE) as pool:
            new = {r["case"]: r for r in pool.map(lambda c: run_case(command, where, c, times), cases(feature, held))}
        keep_marks(feature, held, n, new)
        write_csv(folder(feature, held) / f"results-{n}.csv", RESULT, new.values())
    rows.append({"Round": str(n), "Change": one_line(change), "Commit": commit, "Known cases": "", "Held-back cases": "", "Decision": ""})
    refresh(feature, rows, same_as_best(rows, repo, tree))
    report(feature)


def same_as_best(rows, repo, tree):
    import pack_handoff

    best = best_round(rows[:-1])
    return bool(best and tree) and pack_handoff.git(repo, "rev-parse", "--quiet", "--verify", f"{best['Commit']}^{{tree}}", ok=(0, 1)) == tree


def met(feature, n):
    """True when both scores reach the target and every case that must pass does."""
    parts = [score(results(feature, held, n)) for held in (False, True)]
    return all(passed >= (target(feature) or 1) * total - 1e-9 for passed, total in parts) and not any(is_must(c) for c, _ in failing(feature, n))


def next_step(feature):
    rows = rounds(feature)
    last, best = rows[-1], best_round(rows)
    if last["Decision"].startswith("Open"):
        return "Judge the open outputs, then add the marks."
    undo = f"First undo this round: git revert --no-edit {best['Commit']}..HEAD. " if last["Decision"].startswith("Undo") else ""
    if met(feature, best["Round"]):
        return undo + "The target is met."
    if len(rows) > STOP_AFTER and all(r["Decision"].startswith("Undo") for r in rows[-STOP_AFTER:]):
        return undo + f"Stop. {STOP_AFTER} rounds in a row gave no gain. A person decides what to do."
    known = failing(feature, best["Round"], (False,))
    if not known:
        topics = sorted({c["about"] for c, _ in failing(feature, best["Round"], (True,))})
        return undo + f"Every known case passes, but held-back cases fail. Add new cases about: {', '.join(topics)}."
    groups = {}
    for case, result in known:
        groups.setdefault((not is_must(case), result["failure"] or case["about"]), []).append(case["id"])
    (soft, name), ids = min(groups.items(), key=lambda g: (g[0][0], -len(g[1])))
    return undo + f"Next change: {name} ({', '.join(ids)}{'' if soft else ', must always pass'})."


def report(feature):
    rows = rounds(feature)
    last, best = rows[-1], best_round(rows[:-1])
    print(f"Round {last['Round']}: {last['Change']}")
    for column in ("Known cases", "Held-back cases"):
        print(f"  {column:<16} {last[column]}" + (f"   (round {best['Round']}: {best[column]})" if best else ""))
    print(f"Decision: {last['Decision']}\n{next_step(feature)}")


# ---------------------------------------------------------------- marks of a person or the agent


def save_marks(feature, marks, by):
    """Marks for situations of the prototypes (P-1), or for cases of the newest round (C-1)."""
    if all(m["case"].startswith("P-") for m in marks):
        if by == "agent":
            raise Problem("Only a person grades the prototypes.")
        return grading.grade_prototypes(feature, marks, by)
    rows, marks = rounds(feature), {m["case"]: m for m in marks}
    if not rows:
        raise Problem("There is no round yet.")
    judged = {c["id"]: c for held in (False, True) for c in cases(feature, held) if c["check"] == "judge"}
    wrong = [f"{name} is not a case that someone judges." for name in marks if name not in judged]
    if wrong:
        raise Problem("\n".join(wrong))
    n = rows[-1]["Round"]
    for held in (False, True):
        part = results(feature, held, n)
        for name in part.keys() & marks.keys():
            new, row = marks[name], part[name]
            if by == "agent":
                row["agent"] = new["result"]
            if by != "agent" or row["by"] in ("", "agent"):  # a person's mark wins
                failure = new.get("failure") or judged[name]["about"]
                row.update(result=new["result"], by=by, note=new.get("note", ""), failure=failure if new["result"] == "fail" else "")
        write_csv(folder(feature, held) / f"results-{n}.csv", RESULT, part.values())
    refresh(feature, rows, "same build" in rows[-1]["Decision"].lower())


def mark(feature, path, by):
    marks = [m for m in read_csv(Path(path)) if m.get("result")]
    wrong = [f"{m['case']}: result is '{m['result']}'. Use pass or fail." for m in marks if m["result"] not in ("pass", "fail")]
    if wrong or not marks:
        raise Problem("\n".join(wrong) or f"{path} has no marks.")
    save_marks(feature, marks, by)
    (grading.report if marks[0]["case"].startswith("P-") else report)(feature)


# ---------------------------------------------------------------- other tools


def promptfoo(feature, repo):
    command, where, _, _ = place(feature, repo)
    kinds = {"is": "equals", "contains": "contains-all", "not": "not-contains-any", "judge": "llm-rubric"}
    tests = []
    for case in cases(feature, False):
        parts = [line.strip() for line in case["expected"].splitlines() if line.strip()]
        tests.append({"description": f"{case['id']} {case['about']}", "vars": {"input": case["input"]},
                      "assert": [{"type": kinds[case["check"]], "value": parts if case["check"] in ("contains", "not") else case["expected"]}]})
    config = {"description": f"Eval pack: {Path(feature).name}", "prompts": ["{{input}}"],
              "providers": [{"id": f"exec:{shlex.join(command)}", "label": "this build", "config": {"basePath": str(Path(where).resolve())}}], "tests": tests}
    path = folder(feature, False) / "promptfooconfig.json"
    path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"cd {shlex.quote(str(Path(where).resolve()))} && npx promptfoo@latest eval -c {shlex.quote(str(path.resolve()))}")


# ---------------------------------------------------------------- for check_handoffs.py


def in_words(feature):
    """Where the evals of a feature are, for the tables of /start and /status."""
    rows, log, known, held = grading.rows_of(feature), rounds(feature), cases(feature, False), cases(feature, True)
    if log:
        best = best_round(log) or log[-1]
        return f"{best['Known cases']} known, {best['Held-back cases']} held-back cases pass. Target {target(feature) or 0:.0%}"
    if known or held:
        return f"{len(known) + len(held)} cases, target {target(feature) or 0:.0%}. Not run yet"
    if slice_field(feature, "Target"):
        return "No cases yet"
    waiting = sum(not r["result"] for r in rows)
    if rows and not waiting:
        return f"Graded: {grading.grades(rows)}"
    if (Path(feature) / "product-slice.md").is_file():
        return "Not needed"
    return f"{waiting} results wait for a grade" if rows else "None yet"


def check(feature, docs, issues):
    """The slice says if an eval pack is needed. READY needs a score at the target, for the commit that QA verified."""
    def add_issue(code, file, message):
        issues.append(ch.Issue(code, file, message))

    text = docs.get("product-slice", "")
    body, (graded, runs) = ch.section(text, section_of(text)), grading.person_graded(feature)
    if not body:  # a missing section has its own message
        return
    if re.search(r"^n/a: \S", body, re.M):
        if runs:
            add_issue("EVALS_SKIPPED", "product-slice.md", "A person graded results of the prototype, so the build needs evals too. Fill in the lines under Evals.")
        return
    for label, pattern, what in (("Good means", r"\S", "says what a person who does this job would accept."), ("Target", r"\d\s*%", "names the share of the cases that must pass, such as 90%."),
                                 ("Never", r"\S", "says what may not happen in any case."), ("Judged by", r"\S", "names the person who says if an output is good.")):
        if not re.search(pattern, slice_field(feature, label)):
            add_issue("NO_EVAL_TARGET", "product-slice.md", f"'- {label}:' in Evals {what}")
    gate_waits = ch.decision_value(docs.get("gate-a-decision", ""), "Decision") == "PENDING"
    if not (gate_waits or "delivery-evidence" in docs) or target(feature) is None:
        return
    known, held = cases(feature, False), cases(feature, True)
    if not known or not held:
        add_issue("NO_CASES", "evals/cases.csv", "The slice has a target under Evals, but no cases or no held-back cases. /agentic-pm:spec writes them before Gate A.")
        return
    unused = [p for p in graded if p not in GRADED.findall(" ".join(c["from"] for c in known))]
    if unused:
        add_issue("GRADES_NOT_USED", "evals/cases.csv", f"A person graded {', '.join(unused)}, but no case comes from {'it' if len(unused) == 1 else 'them'}. Write the ID in the column 'from'.")
    for problem in case_problems(known + held):
        add_issue("BAD_CASE", "evals/cases.csv", problem)
    if "delivery-evidence" not in docs:
        return
    if not ch.field(docs["delivery-evidence"], "Build", "Run a case"):
        add_issue("NO_CASE_COMMAND", "delivery-evidence.md", "'- Run a case:' in Build is empty. Name the command that runs one test case.")
    evidence, rows = docs["delivery-evidence"], rounds(feature)
    if ch.decision_value(evidence, "Verdict") != "READY":
        return
    if not rows:
        add_issue("CASES_NOT_RUN", "evals/rounds.md", "Verdict is READY but no round ran the cases.")
        return
    last, built = rows[-1], ch.field(evidence, "Build", "Commit").strip("`")
    parts = [results(feature, False, last["Round"]), results(feature, True, last["Round"])]
    done = [r for part in parts for r in part.values()]
    if {c["id"] for c in known + held} - {r["case"] for r in done}:
        add_issue("CASES_NOT_RUN", "evals/rounds.md", f"Round {last['Round']} did not run every case.")
    if last["Decision"].startswith("Undo") or not (built.startswith(last["Commit"]) or last["Commit"].startswith(built)):
        add_issue("SCORE_OF_OTHER_BUILD", "evals/rounds.md", f"Round {last['Round']} ({last['Decision']}) scored {last['Commit']}, but QA verified {built}. Run the cases on this build.")
    if any(r["result"] == "open" for r in done):
        add_issue("CASES_NOT_JUDGED", "evals/rounds.md", "Some outputs of the last round are not judged.")
    if any(c["check"] == "judge" for c in known + held) and not human_marks(feature, rows):
        add_issue("NOBODY_READ", "evals/rounds.md", "Only an agent judged the outputs. A person reads some of them before READY.")
    if any(is_must(c) for c, _ in failing(feature, last["Round"])):
        add_issue("MUST_PASS_FAILS", "evals/rounds.md", "Verdict is READY but a case that must always pass fails.")
    elif not met(feature, last["Round"]):
        add_issue("BELOW_TARGET", "evals/rounds.md", f"{last['Known cases']} known and {last['Held-back cases']} held-back cases pass. The target is {target(feature):.0%}.")
    stated = re.findall(r"\d+ of \d+", ch.field(evidence, "Test results", SECTION) or ch.field(evidence, "Test results", OLD_SECTION))[:2]
    if stated != ["{} of {}".format(*score(part)) for part in parts]:
        add_issue("SCORE_NOT_STATED", "delivery-evidence.md", f"'- Evals:' in Test results must say {last['Known cases']} known cases and {last['Held-back cases']} held-back cases.")


def main(argv):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="action", required=True, metavar="ACTION")
    for name, args in (("try", ("situations?",)), ("grade", ()), ("mark", ("marks",)), ("add", ("cases",)), ("run", ("repo?",)), ("promptfoo", ("repo?",))):
        s = sub.add_parser(name)
        for arg in ("feature", *args):
            s.add_argument(arg.rstrip("?"), nargs="?" if arg.endswith("?") else None)
        if name == "grade":
            s.add_argument("--file", action="store_true", help="Write the page to a file, for a person on another computer")
            s.add_argument("--no-browser", action="store_true", help="Print the address and do not open it")
        if name == "add":
            s.add_argument("--by", help="The person who looked at the cases")
        if name == "run":
            s.add_argument("--change", required=True, help="What this round changed, in a few words")
            s.add_argument("--times", type=int, default=1, help="Run each case more than once. Use 3 when a model writes the output")
        if name == "mark":
            s.add_argument("--by", required=True, help="The person's name, or 'agent'")
    a = p.parse_args(argv)
    try:
        if a.action == "try":
            grading.try_out(a.feature, read_csv(Path(a.situations)) if a.situations else ())
            grading.report(a.feature)
        elif a.action == "grade":
            grading.write_page(a.feature) if a.file else grading.serve(a.feature, not a.no_browser)
        elif a.action == "add":
            add(a.feature, a.cases, a.by)
        elif a.action == "run":
            run(a.feature, a.repo, a.change, max(1, a.times))
        elif a.action == "mark":
            mark(a.feature, a.marks, a.by)
        else:
            promptfoo(a.feature, a.repo)
    except Problem as why:
        print(f"Stopped: {why}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    import eval_pack  # the same module that grading.py uses, so that both know the same Problem

    sys.exit(eval_pack.main(sys.argv[1:]))
