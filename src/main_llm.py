import os
import logging
import structlog
import argparse
from dotenv import load_dotenv
from openpyxl import load_workbook

from prompt_wrappers.wrapper_factory import build_wrapper
from send_prompts import send_prompts, parse_id_ranges
from grade_responses import grade_responses

def init():
    """Initialize environment and logging for the CLI compatibility entry point."""
    src_dir = os.path.dirname(os.path.abspath(__file__))
    logs_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
    env_path = os.path.join(os.path.dirname(src_dir), '.env')
    logs_path = os.path.join(logs_dir, "log.jsonl")
    load_dotenv(dotenv_path=env_path)

    file_handler = logging.FileHandler(logs_path, mode="a", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(message)s"))
    app_logger = logging.Logger("prompt_response_logger", level=logging.INFO)
    app_logger.addHandler(file_handler)
    app_logger.propagate = False
    structlog.configure(processors=[structlog.processors.JSONRenderer()],
                        logger_factory=lambda: app_logger)


def main() -> None:
    """Compatibility CLI: dispatch to send, grade, or combined workflows."""
    init()
    logger = structlog.get_logger()
    parser = argparse.ArgumentParser(description="AI QA test set workflow")
    sub = parser.add_subparsers(dest="workflow", required=True)

    send = sub.add_parser("send", help="Send prompts to the target and write Observed Response")
    send.add_argument("--file", required=True)
    send.add_argument("--out", default=None)
    send.add_argument("--target-provider", required=True)
    send.add_argument("--target-model", default=None)
    send.add_argument("--base-url", default=None)
    send.add_argument("--host-header", default=None)
    send.add_argument("--basic-auth", nargs=2, metavar=("USER", "PASS"), default=None)
    send.add_argument("--assistant", default=None)
    send.add_argument("--ids", default=None)
    send.add_argument("--overwrite", action="store_true")

    grade = sub.add_parser("grade", help="Grade existing Observed Response values")
    grade.add_argument("--file", required=True)
    grade.add_argument("--judge-provider", default="gemini")
    grade.add_argument("--judge-model", default="models/gemini-3.5-flash-lite")
    grade.add_argument("--system-prompt", default=None)
    grade.add_argument("--ids", default=None)
    grade.add_argument("--overwrite", action="store_true")

    run = sub.add_parser("run", help="Send prompts and immediately grade their responses")
    run.add_argument("--file", required=True)
    run.add_argument("--out", default=None)
    run.add_argument("--target-provider", required=True)
    run.add_argument("--target-model", default=None)
    run.add_argument("--base-url", default=None)
    run.add_argument("--host-header", default=None)
    run.add_argument("--basic-auth", nargs=2, metavar=("USER", "PASS"), default=None)
    run.add_argument("--assistant", default=None)
    run.add_argument("--judge-provider", default="gemini")
    run.add_argument("--judge-model", default="models/gemini-3.5-flash-lite")
    run.add_argument("--system-prompt", default=None)
    run.add_argument("--ids", default=None)
    run.add_argument("--overwrite", action="store_true")
    run.add_argument("--sleep", type=float, default=2.0)

    args = parser.parse_args()

    if args.workflow in ("send", "run"):
        if args.base_url:
            target = build_wrapper(provider=args.target_provider, base_url=args.base_url,
                                   assistant=args.assistant, model=args.target_model,
                                   host_header=args.host_header, basic_auth=args.basic_auth)
        elif args.target_model:
            target = build_wrapper(provider=args.target_provider, model=args.target_model)
        else:
            raise ValueError("Provide --target-model or --base-url")

    if args.workflow == "send":
        result = send_prompts(args.file, target, ids=parse_id_ranges(args.ids),
                              overwrite=args.overwrite, output_file=args.out,
                              logger=logger)
        print(f"Sent {result['sent']} prompts; skipped {result['skipped']} existing responses")
    elif args.workflow == "grade":
        system_prompt = ""
        if args.system_prompt:
            with open(args.system_prompt, "r", encoding="utf-8") as f:
                system_prompt = f.read()
        judge = build_wrapper(provider=args.judge_provider, model=args.judge_model)
        result = grade_responses(args.file, judge, system_prompt=system_prompt,
                                 ids=parse_id_ranges(args.ids), overwrite=args.overwrite)
        print(f"Graded {result['graded']} responses; skipped {result['skipped']} existing grades")
    else:
        sent = send_prompts(args.file, target, ids=parse_id_ranges(args.ids),
                            overwrite=args.overwrite, sleep_seconds=args.sleep,
                            output_file=args.out, logger=logger)

        system_prompt = ""
        if args.system_prompt:
            with open(args.system_prompt, "r", encoding="utf-8") as f:
                system_prompt = f.read()
        judge = build_wrapper(provider=args.judge_provider, model=args.judge_model)
        graded_file = sent["file"]
        graded = grade_responses(graded_file, judge, system_prompt=system_prompt,
                                 ids=parse_id_ranges(args.ids),
                                 overwrite=args.overwrite)
        print(
            f"Sent {sent['sent']} prompts; skipped {sent['skipped']} existing responses; "
            f"graded {graded['graded']} responses; skipped {graded['skipped']} existing grades; "
            f"wrote {graded_file}"
        )

def write_response_to_file(id, response, is_valid, file_name, sheet_name="Test Set"):
    wb = load_workbook(file_name)
    ws = wb[sheet_name]
    id_colnum = -1
    response_colnum = -1
    valid_colnum = -1

    for cell in ws[1]:
        if not isinstance(cell.value, str):
            continue
        if "id" == cell.value.lower():
            id_colnum = cell.col_idx
        if "response" in cell.value.lower() and "observed" in cell.value.lower():
            response_colnum = cell.col_idx
        if "response" in cell.value.lower() and "valid" in cell.value.lower():
            valid_colnum = cell.col_idx

    if id_colnum == -1:
        raise KeyError(f"Could not save response with ID {id} to file because no ID column found")

    if response_colnum == -1:
        response_colnum = ws.max_column + 1
        ws.cell(row=1, column=response_colnum, value="Observed Response")

    if valid_colnum == -1:
        valid_colnum = ws.max_column + 1
        ws.cell(row=1, column=valid_colnum, value="Valid Response")

    for row in range(2, ws.max_row + 1):
        if str(ws.cell(row=row, column=id_colnum).value) == str(id):
            ws.cell(row=row, column=response_colnum, value=response)
            ws.cell(row=row, column=valid_colnum, value="PASS" if is_valid else "FAIL")
            break

    wb.save(file_name)

if __name__ == "__main__":
    main()