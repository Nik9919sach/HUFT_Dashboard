"""One engine run.

For every linked folder that is not paused: list its files, skip those the ledger already
settled, then for each new or changed file read its headers, work out the report, and load it.
After all folders, rebuild the dashboard numbers once if anything was loaded (or if the last
rebuild failed). Problems with one file or one folder never stop the others.

Outcomes written to the ledger:
  loaded          in place, counted in the next rebuild
  not_recognised  headers match no report (kept aside until the file changes)
  ambiguous       headers match two reports equally (kept aside until the file changes)
  unsupported     a Google Docs or Sheets file
  rejected        recognised, but the content cannot be loaded (for example no rows)
  failed          something went wrong while fetching or copying; tried again next run
"""
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from engine import signatures
from engine.headers import read_headers
from engine.ledger import Folder, Ledger
from engine.loader import LoadError, install
from engine.sources import Source, SourceError
from pipeline import build as pipeline_build

NOT_RECOGNISED = "The columns do not match any report the dashboard knows."
EMPTY = "The file is empty."


@dataclass(frozen=True)
class RunReport:
    loaded: int
    not_loaded: int
    errors: tuple[str, ...]
    rebuilt: bool


def _ambiguous(candidates):
    names = " and ".join(signatures.LABELS.get(c, c) for c in candidates)
    return f"The columns match more than one report ({names}), so it was not loaded."


def _handle(file, source, folder, ledger, data_dir, now):
    """Settle one file. Returns its outcome."""
    def rec(outcome, report_type=None, reason=""):
        ledger.record(folder.id, file.file_id, file.name, file.checksum, outcome, report_type, reason, now)
        return outcome

    if not file.supported:
        return rec("unsupported", reason=file.note)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / ("download" + Path(file.name).suffix.lower())   # Drive names may hold : ? * and so on
            source.download(file, local)
            try:
                columns = read_headers(local)
            except ValueError:
                return rec("not_recognised", reason=EMPTY)
            found = signatures.recognise(columns)
            if found.status == "none":
                return rec("not_recognised", reason=NOT_RECOGNISED)
            if found.status == "ambiguous":
                return rec("ambiguous", reason=_ambiguous(found.candidates))
            try:
                install(local, found.report_type, file.name, data_dir, now)
            except LoadError as exc:
                return rec("rejected", found.report_type, str(exc))
            ledger.set_flag("needs_rebuild", True)   # before "loaded", so a crash here still rebuilds next run
            return rec("loaded", found.report_type)
    except Exception as exc:  # network, disk: try again next run
        return rec("failed", reason=f"Could not fetch or copy the file: {exc}")


def run_once(*, now: datetime, ledger: Ledger, make_source: Callable[[Folder], Source], data_dir, out_dir,
             build_fn=pipeline_build.build, code=None) -> RunReport:
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    run_id = ledger.start_run(now, code)
    loaded = not_loaded = 0
    errors = []
    for folder in ledger.folders():
        if folder.paused:
            continue
        try:
            source = make_source(folder)
            files = source.list_files()
        except SourceError as exc:
            errors.append(f"{folder.label}: {exc}")
            continue
        for file in sorted(files, key=lambda f: (f.modified, f.name)):   # oldest first, so the newest wins
            if ledger.is_final(folder.id, file.file_id, file.checksum):
                continue
            outcome = _handle(file, source, folder, ledger, data_dir, now)
            if outcome == "loaded":
                loaded += 1
            else:
                not_loaded += 1
    rebuilt = False
    if ledger.get_flag("needs_rebuild"):
        try:
            build_fn(data_dir, out_dir)
            ledger.set_flag("needs_rebuild", False)
            rebuilt = True
        except Exception as exc:
            errors.append(f"Updating the dashboard numbers failed: {exc}")
    ledger.finish_run(run_id, now, loaded, not_loaded, "; ".join(errors))
    return RunReport(loaded, not_loaded, tuple(errors), rebuilt)
