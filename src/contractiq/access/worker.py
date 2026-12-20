"""Worker ownership checks for the isolated identity model.

The live worker still loads a blob by job.document_id. This module is the
required check for a later serving integration. It is not called by the
current executor.
"""

from contractiq.access.directory import IdentityDirectory
from contractiq.access.models import Decision, ResourceRef, WorkerPrincipal
from contractiq.access.authorization import authorize


def validate_job_execution(
    directory: IdentityDirectory,
    *,
    worker_id: str,
    job_id: str,
    job_organization_id: str,
    document_id: str,
) -> Decision:
    job = directory.job(job_id)
    if job is None:
        return Decision(allowed=False, code="not_found", reason="resource was not found")
    if job.organization_id != job_organization_id or job.document_id != document_id:
        return Decision(
            allowed=False,
            code="ownership_mismatch",
            reason="the job organization or document does not match the stored job",
        )
    owned = directory.document(job.organization_id, job.document_id)
    if owned is None or owned.organization_id != job.organization_id:
        return Decision(
            allowed=False,
            code="ownership_mismatch",
            reason="the job document is not owned by the job organization",
        )
    return authorize(
        directory,
        WorkerPrincipal(kind="worker", worker_id=worker_id),
        "worker.execute",
        ResourceRef(resource_type="job", resource_id=job_id, organization_id=job.organization_id),
    )
