import os
import sys
import tempfile
import unittest
import json
import logging
from unittest.mock import MagicMock, patch

import pandas as pd
import structlog

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import main_llm as main


class MainTests(unittest.TestCase):
    def test_init_writes_structlog_to_jsonl(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "log.jsonl")
            handler = logging.FileHandler(path, encoding="utf-8")
            with patch.object(main.logging, "FileHandler", return_value=handler):
                main.init()
                logger = structlog.get_logger()
                logger.info("prompt/response", user_prompt="Question")

            handler.flush()
            handler.close()
            with open(path, "r", encoding="utf-8") as f:
                entry = json.loads(f.readline())
            self.assertEqual(entry["event"], "prompt/response")
            self.assertEqual(entry["user_prompt"], "Question")

    def test_send_prompts_logs_received_response(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "responses.xlsx")
            pd.DataFrame([{"ID": 1, "User prompt": "Question"}]).to_excel(
                path, sheet_name="Test Set", index=False
            )
            target = MagicMock()
            target.prompt.return_value = {
                "text": "Answer",
                "model_version": "test/model",
            }
            logger = MagicMock()

            main.send_prompts(path, target, sleep_seconds=0, logger=logger)

            logger.info.assert_called_once()
            call = logger.info.call_args
            self.assertEqual(call.args[0], "prompt/response")
            self.assertEqual(call.kwargs["user_prompt"], "Question")
            self.assertEqual(call.kwargs["response"], "Answer")
            self.assertEqual(call.kwargs["model"], "test/model")

    def test_write_response_to_existing_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "responses.xlsx")
            pd.DataFrame([
                {"ID": 1, "Observed Response": "", "Valid Response": ""},
                {"ID": 2, "Observed Response": "", "Valid Response": ""},
            ]).to_excel(path, sheet_name="Test Set", index=False)

            main.write_response_to_file(2, "Test response", True, path)
            result = pd.read_excel(path, sheet_name="Test Set")
            row = result.loc[result["ID"] == 2].iloc[0]
            self.assertEqual(row["Observed Response"], "Test response")
            self.assertEqual(row["Valid Response"], "PASS")

    def test_write_response_adds_missing_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "responses.xlsx")
            pd.DataFrame([{"ID": 7, "Prompt": "Question"}]).to_excel(path, sheet_name="Test Set", index=False)

            main.write_response_to_file(7, "Answer", False, path)
            result = pd.read_excel(path, sheet_name="Test Set")
            row = result.iloc[0]
            self.assertEqual(row["Observed Response"], "Answer")
            self.assertEqual(row["Valid Response"], "FAIL")

    def test_write_response_missing_id_column_raises_key_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "responses.xlsx")
            pd.DataFrame([{"Prompt": "Question", "Response": ""}]).to_excel(path, sheet_name="Test Set", index=False)

            with self.assertRaises(KeyError):
                main.write_response_to_file(1, "Answer", True, path)


if __name__ == "__main__":
    unittest.main()
