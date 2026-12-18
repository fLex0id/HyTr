#!/usr/bin/env python3
"""HYTR passive health classification, independent of the transport and UI.

Input is a closed, non-overlapping observation window from a scoped adapter.
Missing metrics are None, never zero. No network probes or remediation.
"""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Window:
    local: str = "unknown"  # active, failed, maintenance, unknown
    attempts: Optional[int] = None  # authenticated user work, not UDP packets
    successes: Optional[int] = None  # completed user work in the same cohort
    failures: Optional[int] = None  # terminal transport failures in that cohort
    control_ok: Optional[bool] = None  # existing, fresh independent health evidence
    external_corroboration: bool = False  # independent path evidence, not silence
    local_only: bool = False  # local service observation, not path evidence

    def __post_init__(self):
        if self.local not in ("active", "failed", "maintenance", "unknown"):
            raise ValueError("invalid local state")
        for value in (self.attempts, self.successes, self.failures):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("invalid observation counter")
        if self.attempts is not None:
            if (self.successes or 0) + (self.failures or 0) > self.attempts:
                raise ValueError("inconsistent observation cohort")
        if self.control_ok is not None and type(self.control_ok) is not bool:
            raise ValueError("invalid control evidence")
        if type(self.local_only) is not bool:
            raise ValueError("invalid local observation scope")
        if type(self.external_corroboration) is not bool:
            raise ValueError("invalid external evidence")


def classify(w: Window) -> str:
    """Conservative provisional classification; thresholds are candidate defaults."""
    if w.local == "maintenance":
        return "MAINTENANCE"
    if w.local == "failed":
        return "LOCAL_FAILURE"
    if w.local != "active":
        return "UNKNOWN"
    if w.local_only:
        return "LOCAL_OK"
    if w.attempts is not None and w.failures is not None:
        if w.attempts >= 3 and w.failures * 2 >= w.attempts:
            return "FILTERING_SUSPECTED" if w.external_corroboration else "DEGRADED"
    if w.control_ok is False:
        return "DEGRADED"
    if w.attempts == 0 and w.successes == 0 and w.failures == 0 and w.control_ok is True:
        return "IDLE"
    if (w.attempts is not None and w.attempts > 0 and w.successes is not None
            and w.failures is not None and w.failures == 0
            and w.successes == w.attempts):
        return "HEALTHY"
    if w.control_ok is True:
        return "REACHABLE"  # positive scoped control, user activity unknown
    return "UNKNOWN"


@dataclass(frozen=True)
class State:
    status: str = "UNKNOWN"
    candidate: str = "UNKNOWN"
    streak: int = 0
    incident: str = ""  # remains latched through idle/unknown/maintenance
    incident_since: int = 0
    last_window: Optional[int] = None
    window_period: Optional[int] = None


@dataclass(frozen=True)
class Transition:
    state: State
    event: Optional[str] = None  # notification only on confirmed incident/recovery


DEFAULT_PERIOD = 300
SUPPORTED_PERIODS = (120, 300)


BAD = frozenset(("DEGRADED", "FILTERING_SUSPECTED", "LOCAL_FAILURE"))


def advance(old: State, w: Window, window_end: int, period: int = DEFAULT_PERIOD) -> Transition:
    """Deduplicate windows; require persistence and positive recovery evidence.

    window_end is the end of a completed window, in seconds since epoch.
    After gaps, reboot, or clock rollback, callers must not reuse stale evidence.
    A change of sampling period starts a new confirmation streak.
    An UNKNOWN result never clears a reported incident.
    """
    if type(window_end) is not int or window_end <= 0 or type(period) is not int or period not in SUPPORTED_PERIODS:
        raise ValueError("invalid observation time")
    if old.last_window is not None and window_end <= old.last_window:
        return Transition(old)
    status = classify(w)
    consecutive = (old.last_window is not None and old.window_period == period
                   and window_end - old.last_window == period)
    streak = old.streak + 1 if consecutive and old.candidate == status else 1
    incident, since, event = old.incident, old.incident_since, None
    confirmed = old.status
    if status in BAD:
        required = 2 if status == "LOCAL_FAILURE" else 3
        if streak >= required:
            confirmed = status
            if not incident:
                incident, since, event = status, max(0, window_end - streak * period), status
            elif incident != status:
                incident, event = status, status
        elif not incident:
            confirmed = "UNKNOWN"
    elif status in ("HEALTHY", "REACHABLE", "LOCAL_OK"):
        if streak >= 2:
            confirmed = status
            if incident and (status != "LOCAL_OK" or incident == "LOCAL_FAILURE"):
                event, incident, since = "RECOVERED", "", 0
        elif not incident:
            confirmed = "UNKNOWN"
    else:
        confirmed = status
    return Transition(State(confirmed, status, min(streak, 1000000), incident, since, window_end, period), event)
