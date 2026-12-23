"""The run log as an Excel file, for the Settings page's download button: one sheet with a row per
run, one sheet with every file each run looked at. Plain cells only, so it opens anywhere."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font

from engine.signatures import LABELS

RESULT = {"loaded": "Loaded", "not_recognised": "Not recognised", "ambiguous": "Matches two reports",
          "unsupported": "Not a CSV or Excel file", "rejected": "Could not load", "failed": "Will try again next run"}


def _seconds(run):
    steps = run.get("steps") or {}
    return round(sum(steps.values())) if steps else None


def _bold_header(ws, headers):
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"


def workbook_bytes(ledger, runs=200, file_runs=30):
    """The newest runs (up to runs) and the files of the newest file_runs of them."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Runs"
    _bold_header(ws, ["Started", "Finished", "Started by", "Files seen", "New", "Changed", "Skipped",
                      "Loaded", "Not loaded", "Stopped", "Seconds taken", "Problem", "Code version"])
    all_runs = ledger.runs(runs)
    for r in all_runs:
        ws.append([r["started"], r["finished"] or "", r["trigger"] or "", r["total"], r["new"], r["changed"],
                   r["skipped"], r["loaded"], r["not_loaded"], "Yes" if r["stopped"] else "No", _seconds(r),
                   r["error"] or "", r["code"] or ""])
    files = wb.create_sheet("Files")
    _bold_header(files, ["Run started", "File", "Report", "Result", "Reason", "New or changed", "Folder", "At"])
    for r in all_runs[:file_runs]:
        for f in ledger.run_files(r["id"]):
            files.append([r["started"], f["name"], LABELS.get(f["report_type"] or "", f["report_type"] or ""),
                          RESULT.get(f["outcome"], f["outcome"]), f["reason"], f["change"], f["folder_label"], f["at"]])
    for sheet, widths in ((ws, [20, 20, 12, 10, 8, 9, 9, 8, 10, 8, 13, 50, 12]),
                          (files, [20, 55, 28, 22, 50, 14, 22, 20])):
        for i, w in enumerate(widths):
            sheet.column_dimensions[chr(65 + i)].width = w
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
