import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from grade_responses import grade_responses
from send_prompts import send_prompts


class WorkflowSeparationTests(unittest.TestCase):
    def test_send_prompts_writes_observed_responses_and_filters_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "responses.xlsx")
            pd.DataFrame([
                {"ID": 1, "User prompt": "One"},
                {"ID": 2, "User prompt": "Two"},
            ]).to_excel(path, sheet_name="Test Set", index=False)
            target = MagicMock()
            target.prompt.return_value = {
                "text": "Answer two",
                "model_version": "test/model",
            }

            result = send_prompts(path, target, ids=["2"], sleep_seconds=0)

            result_df = pd.read_excel(path, sheet_name="Test Set")
            self.assertEqual(result["sent"], 1)
            self.assertTrue(pd.isna(result_df.loc[0, "Observed Response"]))
            self.assertEqual(result_df.loc[1, "Observed Response"], "Answer two")
            target.prompt.assert_called_once_with("Two")

    def test_send_prompts_skips_existing_unless_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "responses.xlsx")
            pd.DataFrame([{
                "ID": 1,
                "User prompt": "Question",
                "Observed Response": "Existing",
            }]).to_excel(path, sheet_name="Test Set", index=False)
            target = MagicMock()

            skipped = send_prompts(path, target, sleep_seconds=0)
            target.prompt.assert_not_called()
            self.assertEqual(skipped["skipped"], 1)

            target.prompt.return_value = {
                "text": "Replacement",
                "model_version": "test/model",
            }
            sent = send_prompts(path, target, overwrite=True, sleep_seconds=0)
            self.assertEqual(sent["sent"], 1)
            result_df = pd.read_excel(path, sheet_name="Test Set")
            self.assertEqual(result_df.loc[0, "Observed Response"], "Replacement")

    @patch("grade_responses.judge_response")
    def test_grade_responses_writes_verdict_and_reason(self, judge_response):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "responses.xlsx")
            pd.DataFrame([
                {"ID": 1, "User prompt": "One", "Observed Response": "Answer"},
                {"ID": 2, "User prompt": "Two", "Observed Response": "Answer"},
            ]).to_excel(path, sheet_name="Test Set", index=False)
            judge_response.return_value = {"passed": True, "reason": "Correct"}

            result = grade_responses(path, MagicMock(), ids=["2"])

            result_df = pd.read_excel(path, sheet_name="Test Set")
            self.assertEqual(result["graded"], 1)
            self.assertTrue(pd.isna(result_df.loc[0, "Valid Response"]))
            self.assertEqual(result_df.loc[1, "Valid Response"], "PASS")
            self.assertEqual(result_df.loc[1, "Notes"], "Correct")
            judge_response.assert_called_once_with(
                "Two", "Answer", path, unittest.mock.ANY, ""
            )


if __name__ == "__main__":
    unittest.main()
