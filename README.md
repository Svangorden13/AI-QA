# AI QA

For validating AI chatbots, features, and tools

## Prerequisites

- Put gemini, openrouter, etc. api keys in src/.env (e.g. GEMINI_API_KEY=<gemini_api_key>, OPENROUTER_API_KEY=<openrouter_api_key>)
- Install required packages found in requirements.txt

## Three-step test workflow

1. **Generate prompts locally:** run `src/test_generator.py`. Its Excel workbook contains `ID`, `User prompt`, `Expected response (rubric)`, validation rules, and blank response columns.
2. **Owner sends prompts:** give the owner the workbook and `src/send_prompts.py` (or `python src/main_llm.py send ...`). The owner runs a command such as:

   ```powershell
   python src/send_prompts.py --file owner_prompts.xlsx --target-provider openrouter --target-model model/name --out owner_responses.xlsx
   ```

   This writes only `Observed Response`; it does not call or configure a judge.
3. **Run grading locally:** return the workbook and run:

   ```powershell
   python src/grade_responses.py --file owner_responses.xlsx --judge-provider gemini --judge-model models/gemini-3.5-flash-lite --system-prompt client_system_prompt.txt
   ```

   This writes `Valid Response` (`PASS`/`FAIL`) and a judge reason in `Notes`, while leaving prompt sending unchanged.

### Send and grade in one local step

If prompts are sent and graded on the same machine, steps 2 and 3 can be combined with the `run` workflow:

```powershell
python src/main_llm.py run --file owner_prompts.xlsx --out owner_responses.xlsx --target-provider openrouter --target-model model/name --judge-provider gemini --judge-model models/gemini-3.5-flash-lite --system-prompt client_system_prompt.txt
```

The command sends each prompt to the target provider, writes `Observed Response` to the output workbook, and immediately grades the responses with the judge provider. `--out` creates or updates `owner_responses.xlsx`; omit it to update `--file` in place. Optional `--ids`, `--overwrite`, and `--sleep` arguments have the same meaning as in the separate send workflow.

For the normal owner handoff, steps 2 and 3 still require separate commands or machines: the owner runs step 2 on their machine, returns the resulting workbook, and the local grader runs step 3 (or transfers the workbook to a machine that can run the combined `run` command).