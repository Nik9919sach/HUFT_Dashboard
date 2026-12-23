"""What a run is doing right now, for the Settings page: the step, files done out of total, the file
being read, the latest files with what happened to each, and the time left.

One Progress lives as long as the service. Each run starts it again. The page asks for a copy
(snapshot) about once a second. A Stop request is kept here and the runner checks it between files.
"""
import threading
import time
from collections import deque

STEPS = [
    ("finding", "Finding files"),
    ("checking", "Checking what is new"),
    ("copying", "Copying new files"),
    ("rebuilding", "Rebuilding numbers"),
    ("filling", "Filling the dashboard"),
]
STEP_NAMES = [s for s, _ in STEPS]

# Used for the time left until a past run gives real times.
DEFAULT_SECONDS = {"finding": 5.0, "rebuilding": 60.0, "filling": 30.0}
DEFAULT_PER_FILE = {"checking": 0.01, "copying": 2.0}
RECENT = 200           # files kept for the live list


class Progress:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._reset()
        self.history = []          # [(steps dict, files copied)] of past good runs, newest first

    def _reset(self):
        self.active = False
        self.trigger = ""
        self.started_at = None     # wall clock text, for the page
        self.step_name = None
        self.step_started = None
        self.run_started = None
        self.done = 0
        self.total = 0
        self.current = ""
        self.steps = {}            # step -> seconds it took
        self.counts = {"new": 0, "changed": 0, "skipped": 0, "loaded": 0, "failed": 0}
        self.to_copy = None        # known once checking ends
        self.days_written = None   # days written to the dashboard database by the fill
        self.recent = deque(maxlen=RECENT)
        self.stopping = False

    # ---- the runner calls these -------------------------------------------------------
    def start(self, trigger, started_at):
        with self._lock:
            self._reset()
            self._stop.clear()
            self.active, self.trigger, self.started_at = True, trigger, started_at
            self.run_started = self._clock()

    def step(self, name, total=0):
        with self._lock:
            now = self._clock()
            if self.step_name is not None and self.step_started is not None:
                self.steps[self.step_name] = round(now - self.step_started, 2)
            self.step_name, self.step_started = name, now
            self.done, self.total, self.current = 0, total, ""
            if name == "copying":
                self.to_copy = total

    def reading(self, name):
        with self._lock:
            self.current = name

    def tick(self, n=1):
        with self._lock:
            self.done += n

    def count(self, key, n=1):
        with self._lock:
            self.counts[key] = self.counts.get(key, 0) + n

    def file(self, name, state, kind=""):
        """A file's line in the live list: state is new, changed, loaded, not_loaded or failed."""
        with self._lock:
            self.recent.appendleft({"name": name, "state": state, "kind": kind})

    def finish(self):
        with self._lock:
            now = self._clock()
            if self.step_name is not None and self.step_started is not None:
                self.steps[self.step_name] = round(now - self.step_started, 2)
            self.active, self.step_name, self.current = False, None, ""
            return dict(self.steps)

    # ---- Stop -------------------------------------------------------------------------
    def request_stop(self):
        with self._lock:
            if not self.active:
                return False
            self.stopping = True
        self._stop.set()
        return True

    @property
    def stop_requested(self):
        return self._stop.is_set()

    # ---- time left --------------------------------------------------------------------
    def _past(self, step):
        """Seconds a step took in the newest past run that had it, and files copied in that run."""
        for steps, copied in self.history:
            if step in steps:
                return steps[step], copied
        return None, None

    def _estimate(self, step, files):
        secs, copied = self._past(step)
        if step == "copying":
            per = (secs / copied) if secs is not None and copied else DEFAULT_PER_FILE["copying"]
            return per * (files or 0)
        if step == "checking":
            return DEFAULT_PER_FILE["checking"] * (files or 0)
        if secs is not None:
            return secs
        return DEFAULT_SECONDS.get(step, 0.0)

    def _left(self, now):
        """Seconds left for the whole run, or None while it is too early to say."""
        if self.step_name is None:
            return None
        in_step = now - self.step_started
        idx = STEP_NAMES.index(self.step_name)
        if self.total and self.done:
            left_here = in_step / self.done * (self.total - self.done)
        elif self.total and in_step < 2:
            return None
        else:
            left_here = max(self._estimate(self.step_name, self.total) - in_step, 0.0)
        later = 0.0
        for step in STEP_NAMES[idx + 1:]:
            if step == "copying":
                if self.to_copy is None and self.step_name in ("finding", "checking"):
                    # not known yet: every unsettled file so far is a guess at the count
                    later += self._estimate("copying", self.counts["new"] + self.counts["changed"])
                else:
                    later += self._estimate("copying", self.to_copy or 0)
            elif step in ("rebuilding", "filling"):
                if self.to_copy == 0 and idx >= STEP_NAMES.index("copying"):
                    continue      # nothing new: no rebuild unless an older one is owed
                later += self._estimate(step, 0)
        return left_here + later

    def snapshot(self):
        with self._lock:
            now = self._clock()
            elapsed = (now - self.run_started) if self.run_started is not None else 0.0
            left = self._left(now) if self.active else None
            if not self.active:
                percent = None
            elif left is None:
                percent = None
            else:
                percent = int(round(100 * elapsed / (elapsed + left))) if elapsed + left > 0 else 0
                percent = max(1, min(percent, 99))
            steps = []
            seen_current = False
            for name, label in STEPS:
                if name == self.step_name:
                    state, seen_current = "now", True
                elif name in self.steps:
                    state = "done"
                elif not seen_current and self.step_name is None and name in self.steps:
                    state = "done"
                else:
                    state = "next" if self.active else ("done" if name in self.steps else "skipped")
                steps.append({"name": name, "label": label, "state": state, "seconds": self.steps.get(name)})
            return {
                "active": self.active, "trigger": self.trigger, "started": self.started_at,
                "step": self.step_name, "done": self.done, "total": self.total, "current": self.current,
                "elapsed": round(elapsed, 1), "left": None if left is None else round(left),
                "percent": percent, "steps": steps, "counts": dict(self.counts),
                "to_copy": self.to_copy, "recent": list(self.recent)[:60], "stopping": self.stopping,
            }
