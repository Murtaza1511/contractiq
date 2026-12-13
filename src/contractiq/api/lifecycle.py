"""Legal job status changes. The worker and recovery both go through this set."""

ALLOWED: dict[str, frozenset[str]] = {
    "queued": frozenset({"reserved", "failed"}),
    "reserved": frozenset({"running", "queued", "failed", "outcome_unknown"}),
    "running": frozenset({"completed", "failed", "outcome_unknown", "queued"}),
    "outcome_unknown": frozenset({"completed"}),
    "completed": frozenset(),
    "failed": frozenset(),
}


class InvalidTransition(Exception):
    def __init__(self, current: str, new: str) -> None:
        super().__init__(f"cannot move a job from {current} to {new}")
        self.current = current
        self.new = new


def assert_transition(current: str, new: str) -> None:
    if new not in ALLOWED.get(current, frozenset()):
        raise InvalidTransition(current, new)
