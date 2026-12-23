"""One engine run.

Five steps, each shown on the Settings page while the run goes (engine/progress.py):

  finding     list every linked folder that is not paused (names, sizes, times only)
  checking    settle each file against the ledger. A local file with the same size and time as last
              time is skipped without being read. Only new or changed files get a checksum.
  copying     for each new or changed file read its headers, work out the report, and load it
  rebuilding  rebuild the dashboard numbers once if anything was loaded (or a rebuild is owed)
  filling     fill the dashboard's database (the build function reports this step itself)

Stop ends the run after the file it is on. Files already copied stay loaded; the rebuild is then
owed and the next run does it. Problems with one file or one folder never stop the others.

Outcomes written to the ledger:
  loaded          in place, counted in the next rebuild
  not_recognised  headers match no report (kept aside until the file changes)
  ambiguous       headers match two reports equally (kept aside until the file changes)
  unsupported     a Google Docs or Sheets file
  rejected        recognised, but the content cannot be loaded (for example no rows)
  failed          something went wrong while fetching or copying; tried again next run
"""
import inspect
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from engine import signatures
from engine.headers import read_headers
from engine.ledger import Folder, Ledger
from engine.loader import LoadError, install
from engine.progress import Progress
from engine.sources import Known, Source, SourceError
from pipeline import build as pipeline_build

NOT_RECOGNISED = "The columns do not match any report the dashboard knows."
EMPTY = "The file is empty."


@dataclass(frozen=True)
class RunReport:
    loaded: int
    not_loaded: int
    errors: tuple[str, ...]
    rebuilt: bool
    new: int = 0
    changed: int = 0
    skipped: int = 0
    stopped: bool = False
    total: int = 0


def _ambiguous(candidates):
    names = " and ".join(signatures.LABELS.get(c, c) for c in candidates)
    return f"The columns match more than one report ({names}), so it was not loaded."


def _handle(file, source, folder, ledger, data_dir, now, run_id=None, change=None):
    """Settle one file. Returns (outcome, report_type)."""
    def rec(outcome, report_type=None, reason=""):
        ledger.record(folder.id, file.file_id, file.name, file.checksum, outcome, report_type, reason, now,
                      size=file.size if file.size else None, modified=file.modified or None,
                      run_id=run_id, change=change)
        return outcome, report_type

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


def _owner(cls, name):
    return next((c for c in cls.__mro__ if name in c.__dict__), None)


def _scan(source):
    """Step 1 for one folder: the folder listing. Sources without scan(), or that change list_files()
    without changing scan() (test fakes), give the full list at once."""
    scan_owner, list_owner = _owner(type(source), "scan"), _owner(type(source), "list_files")
    if scan_owner is not None and (list_owner is None or issubclass(scan_owner, list_owner)):
        return source.scan()
    return source.list_files()


def _checksum(source, file, known):
    if hasattr(source, "with_checksum"):
        return source.with_checksum(file, known)
    return file


def _takes_progress(fn):
    try:
        return "progress" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def run_once(*, now: datetime, ledger: Ledger, make_source: Callable[[Folder], Source], data_dir, out_dir,
             build_fn=pipeline_build.build, code=None, progress: Progress | None = None,
             trigger="Run now", clock=time.monotonic) -> RunReport:
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    progress = progress or Progress(clock)
    progress.start(trigger, now.isoformat(timespec="seconds"))
    run_id = ledger.start_run(now, code, trigger)
    errors = []
    loaded = not_loaded = new = changed = skipped = total = 0
    stopped = rebuilt = False

    # 1. Finding files
    progress.step("finding")
    listed = []      # (folder, source, [files])
    for folder in ledger.folders():
        if folder.paused:
            continue
        try:
            source = make_source(folder)
            files = sorted(_scan(source), key=lambda f: (f.modified, f.name))   # oldest first, so the newest wins
        except SourceError as exc:
            errors.append(f"{folder.label}: {exc}")
            continue
        except Exception as exc:   # an unexpected listing problem must not stop the other folders
            errors.append(f"{folder.label}: {exc}")
            continue
        listed.append((folder, source, files))
        total += len(files)
        progress.tick(len(files))

    # 2. Checking what is new
    progress.step("checking", total)
    todo = []        # (folder, source, file, change)
    for folder, source, files in listed:
        known = ledger.known_files(folder.id)
        for entry in files:
            if progress.stop_requested:
                stopped = True
                break
            progress.reading(entry.name)
            seen = known.get(entry.file_id)
            try:
                file = _checksum(source, entry, Known(*seen) if seen else None)
            except Exception as exc:   # a file that cannot be read now is tried again next run
                ledger.record(folder.id, entry.file_id, entry.name, "", "failed", None,
                              f"Could not read the file: {exc}", now, run_id=run_id, change="new")
                not_loaded += 1
                progress.count("failed")
                progress.file(entry.name, "failed")
                progress.tick()
                continue
            if ledger.is_final(folder.id, file.file_id, file.checksum):
                skipped += 1
                progress.count("skipped")
                if seen and (seen[1] is None or seen[2] is None) and file.size:
                    ledger.remember_stat(folder.id, file.file_id, file.checksum, file.size, file.modified)
            else:
                change = "changed" if seen and seen[0] and seen[0] != file.checksum else "new"
                if change == "changed":
                    changed += 1
                else:
                    new += 1
                progress.count(change)
                progress.file(file.name, change)
                todo.append((folder, source, file, change))
            progress.tick()
        if stopped:
            break

    # 3. Copying new files
    if not stopped:
        progress.step("copying", len(todo))
        for folder, source, file, change in todo:
            if progress.stop_requested:
                stopped = True
                break
            progress.reading(file.name)
            outcome, report_type = _handle(file, source, folder, ledger, data_dir, now, run_id, change)
            if outcome == "loaded":
                loaded += 1
                progress.count("loaded")
            else:
                not_loaded += 1
                progress.count("failed")
            progress.file(file.name, "loaded" if outcome == "loaded" else "not_loaded",
                          signatures.LABELS.get(report_type or "", ""))
            progress.tick()

    # 4 and 5. Rebuilding numbers, filling the dashboard
    if not stopped and ledger.get_flag("needs_rebuild"):
        progress.step("rebuilding")
        try:
            if _takes_progress(build_fn):
                build_fn(data_dir, out_dir, progress=progress)
            else:
                build_fn(data_dir, out_dir)
            ledger.set_flag("needs_rebuild", False)
            rebuilt = True
        except Exception as exc:
            errors.append(f"Updating the dashboard numbers failed: {exc}")

    steps = progress.finish()
    failed = progress.counts.get("failed", 0)
    ledger.finish_run(run_id, _end_time(now, steps), loaded, not_loaded, "; ".join(errors),
                      total=total, new_files=new, changed=changed, skipped=skipped, failed=failed,
                      stopped=stopped, steps=steps)
    return RunReport(loaded, not_loaded, tuple(errors), rebuilt, new, changed, skipped, stopped, total)


def _end_time(start, steps):
    """When the run ended, from its start and how long its steps took (the clock is passed in)."""
    from datetime import timedelta
    return start + timedelta(seconds=round(sum(steps.values())))
