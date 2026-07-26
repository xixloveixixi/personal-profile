import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from evals.run_interview_review_eval import (
    DEFAULT_FIXTURE_PATH,
    load_fixture,
    main,
    run_cases,
)


class InterviewReviewEvalTests(unittest.TestCase):
    def test_fixture_covers_all_required_scenarios(self):
        cases = load_fixture(DEFAULT_FIXTURE_PATH)
        self.assertEqual(len(cases), 7)
        self.assertEqual(
            {case["scenario"] for case in cases},
            {
                "candidate_pool",
                "project_experience",
                "internship_experience",
                "general_technical",
                "mixed",
                "no_match",
                "unavailable",
            },
        )

    def test_eval_cases_pass(self):
        summary = run_cases(load_fixture(DEFAULT_FIXTURE_PATH))
        self.assertEqual(summary["caseCount"], 7)
        self.assertEqual(summary["passed"], 7)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["passRate"], 1.0)
        self.assertEqual(summary["quality"]["labeledCaseCount"], 4)
        self.assertEqual(summary["quality"]["candidateRecallAt3"], 1.0)
        self.assertEqual(summary["quality"]["candidateMrr"], 1.0)
        self.assertEqual(summary["quality"]["personalCitationPrecision"], 1.0)
        self.assertEqual(summary["quality"]["unsupportedCitationRate"], 0.0)
        self.assertEqual(summary["failures"], [])

    def test_invalid_relevance_annotation_is_rejected(self):
        cases = load_fixture(DEFAULT_FIXTURE_PATH)
        cases[0]["relevant"] = {"notion": ["resume:notion-mismatch"]}
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8") as fixture:
            json.dump({"version": 1, "cases": cases}, fixture)
            fixture.flush()
            with self.assertRaisesRegex(ValueError, "invalid source key"):
                load_fixture(Path(fixture.name))

    def test_runner_returns_nonzero_for_a_failed_fixture(self):
        cases = load_fixture(DEFAULT_FIXTURE_PATH)
        cases[0]["assertions"][0]["equals"] = "wrong"
        summary = run_cases(cases)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["failures"][0]["caseId"], "project_experience_hit")
        self.assertEqual(summary["quality"]["labeledCaseCount"], 3)
        self.assertTrue(summary["failures"][0]["assertions"])

    def test_main_returns_nonzero_and_prints_failure_details(self):
        cases = load_fixture(DEFAULT_FIXTURE_PATH)
        cases[0]["assertions"][0]["equals"] = "wrong"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8") as fixture:
            json.dump({"version": 1, "cases": cases}, fixture)
            fixture.flush()
            output = io.StringIO()
            with redirect_stdout(output):
                return_code = main(["--fixture", fixture.name])
        parsed = json.loads(output.getvalue())
        self.assertEqual(return_code, 1)
        self.assertEqual(parsed["failed"], 1)
        self.assertEqual(parsed["failures"][0]["caseId"], "project_experience_hit")

    def test_command_line_runner_is_green(self):
        service_root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "evals/run_interview_review_eval.py"],
            cwd=service_root,
            env={**dict(PYTHONDONTWRITEBYTECODE="1")},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["caseCount"], 7)
        self.assertEqual(summary["failed"], 0)


if __name__ == "__main__":
    unittest.main()
