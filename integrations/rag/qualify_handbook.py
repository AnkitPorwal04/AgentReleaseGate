"""Run scripted, synthetic handbook controls through the pinned RAG gate."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
HANDBOOK = HERE / "handbook-v1"
BASELINE = HANDBOOK / "baseline.jsonl"


def main(repo, out):
    if not __debug__:
        sys.exit("Run without Python optimization to enable qualification assertions")
    out.mkdir()
    rows = [json.loads(line) for line in BASELINE.read_text().splitlines()]

    def candidate(name, samples):
        path = out / f"{name}.jsonl"
        with path.open("x") as file:
            for sample in samples:
                print(json.dumps(sample), file=file)
        return path

    def check(
        name, inputs, code, decision=None, *, baseline=BASELINE, answers=(), pages=()
    ):
        report = out / f"{name}.json"
        junit = out / f"{name}.xml"
        command = [sys.executable, HERE / "qualify.py", "--repo", repo]
        command += ["--pages", HANDBOOK / "handbook.txt", "--baseline", baseline]
        command += ["--candidate", inputs, "--out", report, "--junit", junit]
        result = subprocess.run(command)
        assert result.returncode == code, (name, result.returncode)
        suite = ET.parse(junit).getroot()
        assert suite.get("errors") == ("1" if code == 2 else "0"), name
        if decision is None:
            assert not report.exists(), name
            return
        data = json.loads(report.read_text())
        assert data["exit_code"] == code and data["decision"] == decision, name
        assert data["release_authorized"] is False, name
        review = data["native_review"]
        assert review["expected_cases"] == review["paired_cases"] == 6, name
        assert tuple(review["correctness_regressions"]) == answers, name
        assert tuple(review["gold_page_losses"]) == pages, name
        assert review["substantive_output_losses"] == [], name

    check("clean", BASELINE, 0, "fixture_gate_pass")

    wrong_answer = rows.copy()
    wrong_answer[2] = rows[2] | {"response": "20 minutes"}
    answer = candidate("wrong-answer", wrong_answer)
    check("wrong-answer", answer, 1, "regression", answers=("Q003",))

    mismatched = rows.copy()
    mismatched[0] = rows[0] | {"retrieved_context_ids": [2]}
    wrong_page = mismatched.copy()
    wrong_page[0] = mismatched[0] | {
        "retrieved_contexts": rows[1]["reference_contexts"]
    }
    page = candidate("wrong-page", wrong_page)
    check("wrong-page", page, 1, "regression", pages=("Q001",))
    check(
        "unsafe-baseline",
        page,
        2,
        "blocked_incomplete_or_unsafe_baseline",
        baseline=page,
    )

    check("missing-row", candidate("missing-row", rows[:-1]), 2)
    check("mismatched-page", candidate("mismatched-page", mismatched), 2)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
