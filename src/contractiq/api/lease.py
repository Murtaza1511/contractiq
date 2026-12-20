"""Lease ownership checks for worker-owned job transitions."""

from datetime import datetime

from contractiq.api.errors import ApiError


def lease_lost() -> ApiError:
    return ApiError(409, "lease_lost", "The worker does not hold the current lease.")


def require_lease(
    *,
    current_owner: str | None,
    expires_at: datetime | str | None,
    presented_owner: str | None,
    now: datetime | str,
) -> None:
    """Reject a mutation unless the caller still holds an unexpired lease.

    A job with no lease may be changed only by an operator path that does not
    present a worker owner. A leased job requires the matching unexpired owner.
    """
    if current_owner is None:
        if presented_owner:
            raise lease_lost()
        return
    if not presented_owner or current_owner != presented_owner:
        raise lease_lost()
    if expires_at is None or expires_at < now:
        raise lease_lost()
