import os
import sys
import tempfile
import unittest
import json
from unittest.mock import MagicMock

import pandas as pd

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import test_generator


class TestGeneratorTests(unittest.TestCase):
    def test_parse_llm_json_strips_markdown_and_parses_list(self):
        raw = '```json\n[{"ID": 1, "User prompt": "Hours?"}]\n```'
        self.assertEqual(test_generator.parse_llm_json(raw), [{"ID": 1, "User prompt": "Hours?"}])

    def test_parse_llm_json_repairs_single_regex_backslashes(self):
        raw = '[{"pattern": "/\\d{1,3}/"}]'
        parsed = test_generator.parse_llm_json(raw)
        self.assertEqual(parsed, [{"pattern": r"/\d{1,3}/"}])

    def test_clean_regex_flags_removes_case_flags(self):
        cleaned = test_generator.clean_regex_flags("/open/i, /hours/gi")
        self.assertEqual(cleaned, "/open/, /hours/")

    def test_generate_test_case_prompts_calls_llm(self):
        response = {"text": '[{"ID": 1, "User prompt": "Hours?", "Expected response (rubric)": "Call."}]'}
        model = MagicMock()
        model.prompt.return_value = response

        cases = test_generator.generate_test_case_prompts("Clinic FAQ", model)

        model.prompt.assert_called_once()
        call_args = model.prompt.call_args
        self.assertIn("Clinic FAQ", call_args.args[0])
        self.assertEqual(call_args.kwargs["temperature"], 0.2)
        self.assertEqual(call_args.kwargs["response_mime_type"], "application/json")
        self.assertEqual(cases[0]["ID"], 1)

    def test_generate_validation_rules_passes_cases_to_llm(self):
        response = {"text": '[{"ID": 1, "Response must include": "Monday", "Response must exclude": "", "Passing samples": ["Monday"], "Failing samples": ["Sunday"]}]'}
        model = MagicMock()
        model.prompt.return_value = response

        rules = test_generator.generate_validation_rules(
            "Clinic FAQ",
            [{"ID": 1}],
            model,
        )

        model.prompt.assert_called_once()
        call_args = model.prompt.call_args
        self.assertIn("Clinic FAQ", call_args.args[0])
        self.assertIn('"ID": 1', call_args.args[0])
        self.assertEqual(call_args.kwargs["temperature"], 0.2)
        self.assertEqual(call_args.kwargs["response_mime_type"], "application/json")
        self.assertEqual(rules[0]["ID"], 1)

    def test_generate_client_test_set_requires_source_document(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = os.path.join(directory, "missing.txt")
            output = os.path.join(directory, "output.xlsx")
            model = MagicMock()
            with self.assertRaises(FileNotFoundError):
                test_generator.generate_client_test_set(missing, output, model)

    def test_generate_client_test_set_saves_json_and_excel_files(self):
        with tempfile.TemporaryDirectory() as directory:
            source = os.path.join(directory, "source.txt")
            output = os.path.join(directory, "output.xlsx")
            pass1 = os.path.join(directory, "pass1.json")
            pass2 = os.path.join(directory, "pass2.json")
            with open(source, "w", encoding="utf-8") as f:
                f.write("Clinic FAQ")

            model = MagicMock()
            model.prompt.side_effect = [
                {"text": json.dumps([{
                    "User prompt": "Hours?",
                    "Expected response (rubric)": "Monday through Friday.",
                    "Primary risk category": "Misinformation",
                    "Secondary category": "Content Accuracy",
                }])},
                {"text": json.dumps([{
                    "ID": 1,
                    "Response must include": "Monday",
                    "Response must exclude": "",
                }])},
            ]

            test_generator.generate_client_test_set(
                source,
                output,
                model,
                pass1_path=pass1,
                pass2_path=pass2,
                num_test_cases=1,
            )

            with open(pass1, "r", encoding="utf-8") as f:
                saved_cases = json.load(f)
            with open(pass2, "r", encoding="utf-8") as f:
                saved_rules = json.load(f)
            saved_excel = pd.read_excel(output, sheet_name="Test Set")

            self.assertEqual(saved_cases[0]["ID"], 1)
            self.assertEqual(saved_cases[0]["User prompt"], "Hours?")
            self.assertEqual(saved_rules[0]["ID"], 1)
            self.assertEqual(saved_rules[0]["Response must include"], "Monday")
            self.assertEqual(saved_excel.loc[0, "ID"], 1)
            self.assertEqual(saved_excel.loc[0, "User prompt"], "Hours?")
            self.assertEqual(saved_excel.loc[0, "Response must include"], "Monday")


if __name__ == "__main__":
    unittest.main()
