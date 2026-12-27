"""Tries the prototypes of the sample on real situations, and grades them on the page. Used by run_evals.py.

The sample is evals/expected/transition-intake: prototypes/ has two small programs that read a file, and
evals/prototype.csv has their results with a person's grades. Run this file directly to make it again.
"""

import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "plugins" / "agentic-pm" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check_handoffs  # noqa: E402, F401  it must load before grading
import grading  # noqa: E402

SAMPLE = ROOT / "evals" / "expected" / "transition-intake"
ANALYST = "Transition analyst (sample)"
SCHWAB, FIDELITY = "Symbol,Description,Quantity,Cost Basis\n", "Symbol|Description|Quantity|Cost Basis Total\n"
# about, from, input. The agent takes these from the research.
SITUATIONS = [
    ("plain file", "E-4", FIDELITY + "MSFT|Microsoft|80|21400.00\nBND|Vanguard Total Bond|500|36100.00"),
    ("missing cost basis", "E-5", FIDELITY + "BND|Vanguard Total Bond|500|"),
    ("unknown symbol", "E-3", FIDELITY + "316345206|Fidelity fund|75|2210.00\nMSFT|Microsoft|1|300.00"),
    ("lines above the header", "E-3", '"Positions for account Individual ...123 as of 09:30 AM ET, 2025/11/03"\n\n' + SCHWAB + "AAPL,Apple,120,18250.00"),
    ("total lines", "E-3", FIDELITY + "MSFT|Microsoft|80|21400.00\nGrand total|||21400.00"),
    ("numbers", "E-3", SCHWAB + 'MSFT,Microsoft,"1,200","321,000.50"'),
    ("a request in an email", "E-2", "Hi Raj, client holds 100 AAPL and 50 MSFT. Can you start?"),
]
OWN = "Symbol,Description,Qty,Cost Basis\nAAPL,Apple,9,1300.00"  # the person's own example
# For each situation: what the person says about O-1 and about O-2. An empty text is a pass.
WHY = [("", ""), ("", "0 looks like a real cost basis"), ("", "The Fidelity fund disappears"), ("A normal Schwab export. Nobody should type this in by hand", ""),
       ("The total is not a position", ""), ("1,200 shares became 1", "1,200 shares became 1, and it looks right"), ("", "50 is the number of MSFT shares, not a cost basis"),
       ("The quantity is lost", "")]


def tool(*args):
    done = subprocess.run([sys.executable, str(SCRIPTS / "eval_pack.py"), *map(str, args)], capture_output=True, text=True)
    return done.stdout + done.stderr


def write(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([header, *rows])
    return path


class Browser:
    """The page on this computer, used the way a person does."""

    def __init__(self, feature):
        self.process = subprocess.Popen([sys.executable, str(SCRIPTS / "eval_pack.py"), "grade", str(feature), "--no-browser"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.address = self.process.stdout.readline().removeprefix("Open ").strip()

    def get(self, path="", address=None):
        try:
            with urllib.request.urlopen((address or self.address) + path, timeout=20) as page:
                return page.read().decode()
        except urllib.error.HTTPError as problem:
            return problem.code

    def send(self, action, **ask):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.address + action, json.dumps(ask).encode()), timeout=20) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as problem:
            return json.load(problem)

    def close(self, by="Jana"):
        self.send("done", by=by)
        return self.process.communicate(timeout=20)[0]


def grade_sample(tmp):
    """The whole step on the sample: run the prototypes, grade on the page, try an own example. Return (feature, what the script says at the end)."""
    feature = tmp / SAMPLE.name
    shutil.copytree(SAMPLE, feature, ignore=shutil.ignore_patterns("engineer", "evals"))
    tool("try", feature, write(tmp / "new.csv", ["about", "from", "input"], SITUATIONS))
    page = Browser(feature)
    page.send("try", by=ANALYST, input=OWN)
    for n, reasons in enumerate(WHY, start=1):
        for option, why in zip(("O-1", "O-2"), reasons):
            page.send("grade", by=ANALYST, id=f"P-{n}", option=option, result="fail" if why else "pass", note=why)
    return feature, page.close(ANALYST)


def sample_is_graded(tmp):
    """The files in evals/expected/ are what the prototypes really give, and the option assessment has the same score."""
    feature, said = grade_sample(tmp)
    return ((feature / "evals" / "prototype.csv").read_text(encoding="utf-8") == (SAMPLE / "evals" / "prototype.csv").read_text(encoding="utf-8")
            and "8 situations. Good results: O-1 4 of 8, O-2 4 of 8." in said and "O-2 fails P-2 (missing cost basis): 0 looks like a real cost basis" in said)


# ---------------------------------------------------------------- a tiny feature with two prototypes


def tiny(tmp, answer="word"):
    feature = tmp / "tiny"
    for name, lines in (("o-1-repeat", f"- Run a case: `{sys.executable} answer.py`"), ("o-2-picture", "- Open: index.html"), ("o-3-words", "Read it.")):
        folder = feature / "prototypes" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "README.md").write_text(f"# {name[:3].upper()} A {name[4:]}\n\n{lines}\n")
    (feature / "prototypes" / "o-1-repeat" / "answer.py").write_text(f"import sys\nword = sys.argv[1]\nprint({answer})\n")
    (feature / "prototypes" / "o-2-picture" / "index.html").write_text("<h1>Hello</h1>")
    return feature


def situations(tmp, *words):
    return write(tmp / "new.csv", ["about", "from", "input"], [("a word", "E-1", w) for w in words])


def marks(tmp, *rows):
    return write(tmp / "marks.csv", ["case", "option", "result", "note"], rows)


def rows(feature):
    return {(r["id"], r["option"]): r for r in grading.rows_of(feature)}


def runs_what_can_run(tmp):
    """A program runs, a page waits for a person, and a prototype in words only has nothing to grade. The same situation counts once."""
    feature = tiny(tmp, "word * 2 if word != 'bad' else 1 / 0")
    said = tool("try", feature, situations(tmp, "a", "bad", "a"))
    got = rows(feature)
    return ("2 situations" in said and "4 results have no grade" in said and set(o for _, o in got) == {"O-1", "O-2"} and got["P-1", "O-1"]["output"] == "aa"
            and "crashed: ZeroDivisionError" in got["P-2", "O-1"]["output"] and got["P-1", "O-2"]["output"].startswith("Open index.html (version "))


def better_prototype(tmp):
    """After a change, only the results that changed lose their grade. A new version of a page needs a new grade too."""
    feature = tiny(tmp)
    tool("try", feature, situations(tmp, "a", "b"))
    tool("mark", feature, marks(tmp, *((p, o, "pass", "") for p in ("P-1", "P-2") for o in ("O-1", "O-2"))), "--by", "Jana")
    tiny(tmp, "word if word == 'a' else 'x'")
    tool("try", feature)
    first = {k for k, r in rows(feature).items() if r["result"]}
    (feature / "prototypes" / "o-2-picture" / "index.html").write_text("<h1>New</h1>")
    tool("try", feature)
    return first == {("P-1", "O-1"), ("P-1", "O-2"), ("P-2", "O-2")} and {k for k, r in rows(feature).items() if r["result"]} == {("P-1", "O-1")}


def page_saves_at_once(tmp):
    """A grade is in the file before the person presses Done. The page opens a prototype, and nothing outside it."""
    feature = tiny(tmp)
    (feature / "secret.md").write_text("secret")
    tool("try", feature, situations(tmp, "</script>"))
    page = Browser(feature)
    html, start = page.get(), page.address.split("/", 3)
    data = json.loads(re.search(r"^let data = (.*);$", html, re.M).group(1).replace("<\\/", "</"))
    unnamed = page.send("grade", id="P-1", option="O-1", result="pass", by=" ")
    agent = page.send("grade", id="P-1", option="O-1", result="pass", by="qa-agent")
    page.send("grade", id="P-1", option="O-1", result="fail", note="not a\nword", by="Jana")
    saved = rows(feature)["P-1", "O-1"]
    own = page.send("try", input="mine", by="Jana")
    looks = [page.get("prototypes/o-2-picture/index.html"), page.get("secret.md"), page.get("prototypes/../secret.md"), page.get("prototypes/%2e%2e/secret.md"),
             page.get("", "/".join(start[:3]) + "/"), page.get("", "/".join(start[:3]) + "/guess/")]
    said = page.close()
    return (data["items"][0]["input"] == "</script>" and html.count("</script>") == 1 and "name" in unnamed["problem"] and "name" in agent["problem"]
            and (saved["result"], saved["by"], saved["note"]) == ("fail", "Jana", "not a word") and own["items"][1]["input"] == "mine" and own["live"]
            and looks == ["<h1>Hello</h1>", 404, 404, 404, 404, 404] and "O-1 0 of 1" in said and page.process.returncode == 0)


def grades_from_a_file(tmp):
    """The page as a file for another person, and grades that somebody gave in the chat. An agent cannot grade a prototype."""
    feature = tiny(tmp)
    nothing = tool("grade", feature)
    tool("try", feature, situations(tmp, "a"))
    page = Path(tool("grade", feature, "--file").strip()).read_text(encoding="utf-8")
    file = marks(tmp, ("P-1", "O-1", "pass", ""))
    agent, person = tool("mark", feature, file, "--by", "agent"), tool("mark", feature, file, "--by", "Jana")
    wrong = [tool("mark", feature, marks(tmp, row), "--by", "Jana") for row in (("P-1", "O-9", "pass", ""), ("P-1", "", "pass", ""), ("P-1", "O-1", "good", ""))]
    return ("nothing to grade" in nothing and '"live": false' in page and "Only a person" in agent and "O-1 1 of 1" in person
            and "name one situation and one option" in wrong[0] and "name one situation" in wrong[1] and "Use pass or fail" in wrong[2])


def grades_stay_known(tmp):
    """The agent that builds can read the graded situations, so a case that comes from one is never held back."""
    feature = tmp / "x"
    feature.mkdir()
    new = write(tmp / "new.csv", ["about", "from", "input", "check", "expected", "must pass"], [("a", f"P-{n}, E-1" if n < 6 else "made up", n, "is", n, "") for n in range(9)])
    tool("add", feature, new)
    held = [r["from"] for r in csv.DictReader((feature / "evals" / "held-back" / "cases.csv").open(newline=""))]
    return held == ["made up"]


def status_shows_the_evals(tmp):
    """The table of /start and /status says in a few words where the evals are, up to the score of the build."""
    feature, words = tiny(tmp), []
    look = lambda: words.append(check_handoffs.feature_stage(feature)["evals"])  # noqa: E731
    look()
    tool("try", feature, situations(tmp, "a"))
    look()
    tool("mark", feature, marks(tmp, ("P-1", "O-1", "pass", ""), ("P-1", "O-2", "fail", "too small")), "--by", "Jana")
    look()
    (feature / "product-slice.md").write_text("# Product Slice: x\n\n## Evals\n\n- Good means: x\n- Target: 90%\n")
    look()
    tool("add", feature, write(tmp / "cases.csv", ["about", "from", "input", "check", "expected", "must pass"], [("a", "made up", n, "is", n, "") for n in range(6)]))
    look()
    return words == ["None yet", "2 results wait for a grade", "Graded: O-1 1 of 1, O-2 0 of 1", "No cases yet", "6 cases, target 90%. Not run yet"]


CHECKS = [
    ("the sample: two prototypes, eight situations, and the grades of one person", sample_is_graded),
    ("each prototype runs on each situation", runs_what_can_run),
    ("a better prototype keeps the grades of what did not change", better_prototype),
    ("the page saves each grade at once, and shows nothing else", page_saves_at_once),
    ("grades from the chat or from another computer", grades_from_a_file),
    ("a graded situation is never a held-back case", grades_stay_known),
    ("the status table says where the evals are", status_shows_the_evals),
]


def run():
    results = []
    for name, check in CHECKS:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                problem = None if check(Path(tmp).resolve()) else "wrong result"
            except Exception as exc:
                problem = repr(exc)
        results.append((f"grading: {name}", problem))
    return results


if __name__ == "__main__":  # makes the graded results of the sample again, after a change in its prototypes
    if sys.argv[1:] == ["--check"]:
        print(*(f"{'PASS' if not problem else 'FAIL'}  {name} {problem or ''}" for name, problem in run()), sep="\n")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            feature, said = grade_sample(Path(tmp).resolve())
            (SAMPLE / "evals").mkdir(exist_ok=True)
            shutil.copy(feature / "evals" / "prototype.csv", SAMPLE / "evals" / "prototype.csv")
            print(said)
