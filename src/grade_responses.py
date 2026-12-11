import argparse

from dotenv import load_dotenv
from openpyxl import load_workbook

from prompt_wrappers.wrapper_factory import build_wrapper
from validation.llm_validator import judge_response

SHEET_NAME = "Test Set"


def find_column(ws, predicate):
    for cell in ws[1]:
        if cell.value and predicate(str(cell.value).lower()):
            return cell.col_idx
    return None


def grade_responses(file_name: str, judge, system_prompt: str = "", sheet_name: str = SHEET_NAME,
                    overwrite: bool = False, ids=None) -> dict:
    """Grade existing Observed Response values with an LLM; never sends prompts to the target."""
    wb = load_workbook(file_name)
    if sheet_name not in wb.sheetnames:
        raise KeyError(f"Sheet {sheet_name!r} not found in {file_name}")
    ws = wb[sheet_name]

    id_col = find_column(ws, lambda h: h.strip() == "id")
    prompt_col = find_column(ws, lambda h: "prompt" in h or "question" in h)
    observed_col = find_column(ws, lambda h: "observed" in h and "response" in h)
    valid_col = find_column(ws, lambda h: "valid" in h and "response" in h)
    notes_col = find_column(ws, lambda h: h == "notes")

    if id_col is None:
        raise KeyError("No ID column found")
    if prompt_col is None:
        raise KeyError("No prompt/question column found")
    if observed_col is None:
        raise KeyError("No Observed Response column found; run send_prompts.py first")
    if valid_col is None:
        valid_col = ws.max_column + 1
        ws.cell(row=1, column=valid_col, value="Valid Response")
    if notes_col is None:
        notes_col = ws.max_column + 1
        ws.cell(row=1, column=notes_col, value="Notes")

    selected = set(str(value) for value in ids) if ids else None
    graded = 0
    skipped = 0

    for row in range(2, ws.max_row + 1):
        test_id = ws.cell(row=row, column=id_col).value
        prompt = ws.cell(row=row, column=prompt_col).value
        observed = ws.cell(row=row, column=observed_col).value
        if prompt is None or observed in (None, ""):
            continue
        if selected is not None and str(test_id) not in selected:
            continue
        if not overwrite and ws.cell(row=row, column=valid_col).value not in (None, ""):
            skipped += 1
            continue

        result = judge_response(str(prompt), str(observed), file_name, judge, system_prompt)
        verdict = "PASS" if result["passed"] else "FAIL"
        ws.cell(row=row, column=valid_col, value=verdict)
        ws.cell(row=row, column=notes_col, value=result["reason"])
        wb.save(file_name)
        graded += 1

    return {"graded": graded, "skipped": skipped, "file": file_name}


def parse_id_ranges(value):
    if not value:
        return None
    ids = []
    for part in str(value).split(','):
        part = part.strip()
        if '-' in part:
            start, end = (int(x.strip()) for x in part.split('-', 1))
            ids.extend(str(i) for i in range(start, end + 1))
        else:
            ids.append(part)
    return ids


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Grade existing Observed Response values from an Excel test set.")
    parser.add_argument("--file", required=True, help="Excel test set containing Observed Response")
    parser.add_argument("--judge-provider", default="gemini")
    parser.add_argument("--judge-model", default="models/gemini-3.5-flash-lite")
    parser.add_argument("--system-prompt", default=None, help="Optional agent system prompt file")
    parser.add_argument("--ids", default=None, help="Optional comma/range list, for example 1-10,25")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    system_prompt = ""
    if args.system_prompt:
        with open(args.system_prompt, "r", encoding="utf-8") as f:
            system_prompt = f.read()

    judge = build_wrapper(provider=args.judge_provider, model=args.judge_model)
    result = grade_responses(args.file, judge, system_prompt=system_prompt,
                             ids=parse_id_ranges(args.ids), overwrite=args.overwrite)
    print(f"Graded {result['graded']} responses; skipped {result['skipped']} existing grades; updated {result['file']}")


if __name__ == "__main__":
    main()
