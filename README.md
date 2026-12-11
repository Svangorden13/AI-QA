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