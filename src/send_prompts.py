import argparse
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from openpyxl import load_workbook

from prompt_wrappers.wrapper_factory import build_wrapper

SHEET_NAME = "Test Set"


def find_column(ws, predicate):
    for cell in ws[1]:
        if cell.value and predicate(str(cell.value).lower()):
            return cell.col_idx
    return None


def send_prompts(file_name: str, target, sheet_name: str = SHEET_NAME, ids=None,
                 overwrite: bool = False, sleep_seconds: float = 2.0,
                 output_file: str = None, logger=None) -> dict:
    """Send workbook prompts to a target agent and write only Observed Response values."""
    source = Path(file_name)
    destination = Path(output_file) if output_file else source

    if output_file:
        import shutil
        shutil.copy2(source, destination)

    wb = load_workbook(destination)
    if sheet_name not in wb.sheetnames:
        raise KeyError(f"Sheet {sheet_name!r} not found in {destination}")
    ws = wb[sheet_name]

    id_col = find_column(ws, lambda h: h.strip() == "id")
    prompt_col = find_column(ws, lambda h: "prompt" in h or "question" in h)
    observed_col = find_column(ws, lambda h: "observed" in h and "response" in h)
    if id_col is None:
        raise KeyError("No ID column found")
    if prompt_col is None:
        raise KeyError("No prompt/question column found")
    if observed_col is None:
        observed_col = ws.max_column + 1
        ws.cell(row=1, column=observed_col, value="Observed Response")

    selected = set(str(value) for value in ids) if ids else None
    sent = 0
    skipped = 0

    for row in range(2, ws.max_row + 1):
        test_id = ws.cell(row=row, column=id_col).value
        prompt = ws.cell(row=row, column=prompt_col).value
        if prompt is None:
            continue
        if selected is not None and str(test_id) not in selected:
            continue

        existing = ws.cell(row=row, column=observed_col).value
        if not overwrite and existing not in (None, ""):
            skipped += 1
            continue

        result = target.prompt(str(prompt))
        if isinstance(result, dict):
            response = result.get("text")
            model = result.get("model_version", "Unknown")
        else:
            response = getattr(result, "text", None)
            model = getattr(result, "model_version", "Unknown")
        if response is None:
            raise RuntimeError(f"Target returned no response for ID {test_id}")

        ws.cell(row=row, column=observed_col, value=str(response))
        wb.save(destination)
        if logger is not None:
            logger.info(
                "prompt/response",
                system_prompt="",
                user_prompt=str(prompt),
                response=str(response),
                time=datetime.now().strftime("%Y/%m/%d %H:%M:%S"),
                model=model,
            )
        sent += 1
        if sleep_seconds:
            time.sleep(sleep_seconds)

    return {"sent": sent, "skipped": skipped, "file": str(destination)}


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
    parser = argparse.ArgumentParser(description="Send User prompt column values to an AI agent and save Observed Response values.")
    parser.add_argument("--file", required=True, help="Excel test set")
    parser.add_argument("--out", default=None, help="Optional output workbook; default updates --file")
    parser.add_argument("--target-provider", required=True)
    parser.add_argument("--target-model", default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--host-header", default=None)
    parser.add_argument("--basic-auth", nargs=2, metavar=("USER", "PASS"), default=None)
    parser.add_argument("--assistant", default=None)
    parser.add_argument("--ids", default=None, help="Optional comma/range list, for example 1-10,25")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--sleep", type=float, default=2.0)
    args = parser.parse_args()

    if args.base_url:
        target = build_wrapper(provider=args.target_provider, base_url=args.base_url,
                               assistant=args.assistant, model=args.target_model,
                               host_header=args.host_header, basic_auth=args.basic_auth)
    elif args.target_model:
        target = build_wrapper(provider=args.target_provider, model=args.target_model)
    else:
        raise ValueError("Provide --target-model or --base-url")

    result = send_prompts(args.file, target, ids=parse_id_ranges(args.ids),
                          overwrite=args.overwrite, sleep_seconds=args.sleep,
                          output_file=args.out)
    print(f"Sent {result['sent']} prompts; skipped {result['skipped']} existing responses; wrote {result['file']}")


if __name__ == "__main__":
    main()
