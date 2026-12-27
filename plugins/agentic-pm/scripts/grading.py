"""A person grades results: first what the prototypes made, later what the build made.

eval_pack.py runs this. evals/prototype.csv has one row for each situation and option:

    id           P-1, P-2 ...: one real situation
    option       O-1, O-2 ...
    about, from  the topic, and where the situation comes from
    input        what goes in
    output       what the prototype made of it
    result       pass or fail, by a person
    by, note     who, and why

A prototype says in its README.md how to try it:

    - Run a case: python3 answer.py     starts in its folder, with the input as the next argument, and prints the result
    - Open: index.html                  a person opens it and tries the situation by hand
"""

import csv
import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from mimetypes import guess_type
from pathlib import Path
from urllib.parse import unquote

import check_handoffs as ch  # it imports this module too, so use ch only inside functions
import eval_pack as pack  # the same

GOOD = "What good looks like"  # the section of option-assessment.md
ROW = ["id", "option", "about", "from", "input", "output", "result", "by", "note"]
PAGE = Path(__file__).resolve().parent.parent / "references" / "grading-page.html"
SECONDS = 120  # for one result
CLOSE_AFTER = 60 * 60  # seconds without a click


# ---------------------------------------------------------------- the prototypes and their results


def options(feature):
    """What a person can grade: [(option, name, folder, command, page to open)]. A prototype in words only has neither."""
    found = []
    for readme in sorted(Path(feature).glob("prototypes/o-*/README.md")):
        text, number = ch.read(readme), re.match(r"o-(\d+)", readme.parent.name)
        run, look = (re.search(rf"^- {label}: `?(.+?)`?\s*$", text, re.M) for label in ("Run a case", "Open"))
        title = re.search(r"^# (?:O-\d+:? *)?(.+)", text, re.M)
        if number and (run or look):
            found.append((f"O-{number.group(1)}", title.group(1).strip() if title else readme.parent.name, readme.parent,
                          shlex.split(run.group(1)) if run else None, look.group(1) if look else None))
    return found


def path_of(feature):
    return pack.folder(feature, False) / "prototype.csv"


def rows_of(feature):
    return pack.read_csv(path_of(feature))


def result_of(folder, command, look, text):
    """What one prototype makes of one situation."""
    if command is None:  # a new version of the page needs a new grade
        files = sorted(p for p in folder.rglob("*") if p.is_file())
        return f"Open {look} (version {hashlib.sha256(b''.join(p.read_bytes() for p in files)).hexdigest()[:6]})"
    try:
        done = subprocess.run([*command, text], cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=SECONDS)
    except subprocess.TimeoutExpired:
        return f"No result after {SECONDS} seconds"
    except OSError as why:
        raise pack.Problem(f"{folder.name}: cannot start '{shlex.join(command)}': {why}")
    return done.stdout.strip() if done.returncode == 0 else "It crashed: " + (done.stderr.strip().splitlines() or ["no message"])[-1]


def try_out(feature, new=()):
    """Run each prototype on each situation. A result that did not change keeps its grade."""
    old = rows_of(feature)
    situations = list({row["id"]: {c: row[c] for c in ("id", "about", "from", "input")} for row in old}.values())
    for row in new:
        if not row.get("input") or not row.get("about"):
            raise pack.Problem("Each situation needs 'about' and 'input'.")
        if row["input"] not in [s["input"] for s in situations]:
            last = max((int(s["id"][2:]) for s in situations), default=0)
            situations.append({"id": f"P-{last + 1}", "about": row["about"], "from": row.get("from") or "made up", "input": row["input"]})
    there = options(feature)
    if not there or not situations:
        raise pack.Problem("No prototype has a line '- Run a case:' or '- Open:' in its README.md." if not there else "There are no situations yet.")
    graded, rows = {(r["id"], r["option"], r["output"]): r for r in old}, []
    for situation in situations:
        for option, _, folder, command, look in there:
            output = result_of(folder, command, look, situation["input"])
            rows.append({**situation, "option": option, "output": output, **{c: graded.get((situation["id"], option, output), {}).get(c, "") for c in ("result", "by", "note")}})
    pack.write_csv(path_of(feature), ROW, rows)
    return rows


def grades(rows):
    """'O-1 4 of 8, O-2 2 of 8': the results that a person called good."""
    count = {}
    for row in rows:
        if row["result"]:
            good, total = count.get(row["option"], (0, 0))
            count[row["option"]] = (good + (row["result"] == "pass"), total + 1)
    return ", ".join(f"{option} {good} of {total}" for option, (good, total) in sorted(count.items()))


def report(feature):
    rows = rows_of(feature)
    count = len({r["id"] for r in rows})
    print(f"{count} situation{'' if count == 1 else 's'}. Good results: {grades(rows) or 'nobody graded yet'}.")
    waiting = sum(not r["result"] for r in rows)
    if waiting:
        print(f"{waiting} results have no grade.")
    for row in rows:
        if row["result"] == "fail":
            print(f"  {row['option']} fails {row['id']} ({row['about']}): {row['note'] or 'no reason'}")


def grade_prototypes(feature, marks, by):
    rows = rows_of(feature)
    for mark in marks:
        fits = [r for r in rows if r["id"] == mark["case"] and mark.get("option") in (r["option"], "", None)]
        if len(fits) != 1:
            raise pack.Problem(f"{mark['case']} {mark.get('option') or ''}: name one situation and one option, such as P-1 and O-1.")
        fits[0].update(result=mark["result"], note=mark.get("note", ""), by=by)
    pack.write_csv(path_of(feature), ROW, rows)


# ---------------------------------------------------------------- the page


def page_data(feature):
    """What the page shows: the newest round of the build, else the prototypes. It never shows a mark of an agent."""
    rounds, data = pack.rounds(feature), {"feature": Path(feature).name}
    if rounds:
        n, items = rounds[-1]["Round"], []
        for held in (False, True):
            done = pack.results(feature, held, n)
            for case in pack.cases(feature, held):
                row = done.get(case["id"])
                if case["check"] == "judge" and row:
                    person = row["by"] not in ("", "agent", "check")
                    items.append({"id": case["id"], "about": case["about"], "input": case["input"], "good": case["expected"], "results": [
                        {"option": "", "name": "What came out", "output": row["output"], "result": row["result"] if person else "", "note": row["note"] if person else ""}]})
        if not items:
            raise pack.Problem("A script can check every case. There is nothing to grade.")
        return {**data, "what": f"the build, round {n}", "good": pack.slice_field(feature, "Good means"), "items": items}
    rows, there = rows_of(feature), {o[0]: o for o in options(feature)}
    if not rows:
        raise pack.Problem("There is nothing to grade yet. Run 'eval_pack.py try' first.")
    items = {}
    for row in rows:
        item = items.setdefault(row["id"], {**{c: row[c] for c in ("id", "about", "input")}, "good": "", "results": []})
        _, name, folder, command, look = there.get(row["option"], (None, "", None, None, None))
        item["results"].append({"option": row["option"], "name": f"{row['option']} {name}", "output": row["output"] if command else "",
                                "open": f"prototypes/{folder.name}/{look}" if look else "", "result": row["result"], "note": row["note"]})
    return {**data, "what": "the prototypes", "good": "", "items": list(items.values()), "own": any(o[3] for o in there.values())}


def page(feature, live):
    data = json.dumps({**page_data(feature), "live": live}, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.read_text(encoding="utf-8").replace("{/*DATA*/}", data)


def write_page(feature):
    """One file to send to a person who grades on another computer. They send back the CSV that it saves."""
    path = pack.folder(feature, bool(pack.rounds(feature))) / "grade.html"  # after a round it shows held-back cases
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page(feature, False), encoding="utf-8")
    print(path)


def serve(feature, open_browser=True):
    """Show the page on this computer only, and save each grade at once. Ends when the person presses Done."""
    page_data(feature)  # say it now if there is nothing to grade
    if os.environ.get("CLAUDE_CODE_REMOTE") == "true" and open_browser:
        raise pack.Problem("This session runs in the cloud, so your browser cannot open its pages. Grade in the chat.")
    feature, lock, last = Path(feature).resolve(), threading.Lock(), [time.monotonic()]
    base = f"/{secrets.token_urlsafe(12)}/"  # other pages and programs cannot guess the address

    def act(action, ask):
        by = " ".join(str(ask.get("by", "")).split())
        if not by or by.lower() == "check" or ch.is_agent_name(by):
            raise pack.Problem("Your name is missing.")
        if action == "grade":
            if ask.get("result") not in ("pass", "fail"):
                raise pack.Problem("Use pass or fail.")
            pack.save_marks(feature, [{"case": ask["id"], "option": ask.get("option", ""), "result": ask["result"], "note": " ".join(str(ask.get("note", "")).split())}], by)
        elif action == "try":
            try_out(feature, [{"about": f"example of {by}", "from": by, "input": str(ask.get("input", "")).strip()}])
        elif action != "done":
            raise pack.Problem("Unknown action.")
        return {**page_data(feature), "live": True}

    class Handler(BaseHTTPRequestHandler):
        def answer(self, status, body, kind="text/html; charset=utf-8"):
            self.send_response(status)
            for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer")):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def place(self):
            last[0] = time.monotonic()
            path = unquote(self.path.split("?")[0])
            return path[len(base):] if path.startswith(base) else None

        def do_GET(self):
            place = self.place()
            if place == "":
                with lock:
                    return self.answer(200, page(feature, True).encode())
            root = feature / "prototypes"
            file = (feature / place).resolve() if place else root
            if root in file.parents and file.is_file():
                kind = guess_type(file.name)[0] or "text/plain"
                return self.answer(200, file.read_bytes(), "text/plain; charset=utf-8" if file.suffix == ".md" else kind)
            self.answer(404, b"Not found")

        def do_POST(self):
            place, body = self.place(), self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if place is None:
                return self.answer(404, b"Not found")
            try:
                with lock:
                    status, said = 200, act(place, json.loads(body))
            except (pack.Problem, KeyError, ValueError) as why:
                status, said = 400, {"problem": str(why)}
            self.answer(status, json.dumps(said, ensure_ascii=False).encode(), "application/json")
            if place == "done" and status == 200:
                threading.Thread(target=server.shutdown).start()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    address = f"http://127.0.0.1:{server.server_port}{base}"
    print(f"Open {address}", flush=True)

    def watch():
        while time.monotonic() - last[0] < CLOSE_AFTER:
            time.sleep(5)
        server.shutdown()

    threading.Thread(target=watch, daemon=True).start()
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(address,), daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    server.server_close()
    (pack.report if pack.rounds(feature) else report)(feature)


# ---------------------------------------------------------------- for check_handoffs.py


def person_graded(feature):
    """The situations with a grade, and True if the prototype gave a result that the build can give too."""
    rows, runs = [r for r in rows_of(feature) if r["result"]], {o[0] for o in options(feature) if o[3]}
    return sorted({r["id"] for r in rows}, key=lambda i: int(i[2:])), any(r["option"] in runs for r in rows)


def check(feature, docs, issues):
    """Before the spec starts, a person graded results and said what good looks like. Or they said why not."""
    text = docs.get("option-assessment", "")
    said = ch.section(text, GOOD)
    if not said or (ch.parse_front_matter(text) or {}).get("status") == "draft" or "gate-a-decision" in docs:
        return

    def add(code, message):
        issues.append(ch.Issue(code, "option-assessment.md", message))

    skipped = re.search(r"^Not graded: \S.*\((.+), \d{4}-\d\d-\d\d\)\.?\s*$", said, re.M)
    if skipped and not ch.is_agent_name(skipped.group(1)):
        return
    rows, chosen = rows_of(feature), ch.chosen_option(text)
    who, right = ch.field(text, GOOD, "Graded by"), grades(rows)
    if not any(r["result"] and r["option"] == chosen for r in rows) or not re.fullmatch(r"\S.*, \d{4}-\d\d-\d\d", who):
        add("NOT_GRADED", f"No person graded a result of {chosen}. Run /agentic-pm:prototype, or write 'Not graded: <why> (<name>, <YYYY-MM-DD>)' under '{GOOD}'.")
        return
    if any(ch.is_agent_name(name) for name in [who.rpartition(",")[0], *(r["by"] for r in rows if r["result"])]):
        add("GRADED_BY_AGENT", "Only a person can say what a good result is.")
    if ch.field(text, GOOD, "Grades") != right:
        add("WRONG_GRADES", f"'- Grades:' must be '{right}', as in evals/prototype.csv.")
    for label in ("Good means", "Never"):
        if ch.field(text, GOOD, label).lower() in ("", "pending"):
            add("NOT_GRADED", f"'- {label}:' in '{GOOD}' is empty. Take it from the reasons that the person gave.")
