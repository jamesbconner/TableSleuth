"""Asks AWS how its maintenance of a table in S3 Tables is going."""

import logging
import re
from collections.abc import Callable, Sequence
from typing import Any, Final, get_args

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from tablesleuth.schemas.connections import JobState, MaintenanceJob, MaintenanceStatus, Replica
from tablesleuth.services.connections.catalogs import properties_of
from tablesleuth.services.connections.errors import (
    ConnectionFailedError,
    NotFoundError,
    explain,
)
from tablesleuth.services.connections.run import call
from tablesleuth.services.storage.aws import aws_session

logger = logging.getLogger(__name__)

type Answer = dict[str, Any]

_BUCKET: Final = re.compile(r"arn:aws[a-z-]*:s3tables:([a-z0-9-]+):\d{12}:bucket/[a-z0-9-]+")
_JOBS: Final = {
    "compaction": "icebergCompaction",
    "snapshots": "icebergSnapshotManagement",
    "files": "icebergUnreferencedFileRemoval",
}


def _client(region: str) -> Any:
    return boto3.Session(botocore_session=aws_session()).client("s3tables", region_name=region)


def _is_missing(error: Exception) -> bool:
    return (
        isinstance(error, ClientError)
        and error.response.get("Error", {}).get("Code") == "NotFoundException"
    )


def _known(value: str, known: Sequence[str]) -> Any:
    """Return a state that AWS sent, or "unknown" if it is a new one."""
    return value.lower() if value.lower() in known else "unknown"


def _read_jobs(status: Answer, configuration: Answer) -> list[MaintenanceJob]:
    jobs = []
    for kind, name in _JOBS.items():
        job = status.get(name, {})
        settings = configuration.get(name, {}).get("settings", {}).get(name, {})
        jobs.append(
            MaintenanceJob.model_validate(
                {
                    "kind": kind,
                    "state": _known(job.get("status", ""), get_args(JobState)),
                    "last_run": job.get("lastRunTimestamp"),
                    "failure": job.get("failureMessage"),
                    "settings": settings,
                }
            )
        )
    return jobs


def _read_replica(answer: Answer) -> Replica:
    # arn:aws:s3tables:<region>:<account>:bucket/<name>
    arn = answer["destinationTableBucketArn"].split(":")
    return Replica(
        bucket=arn[-1].removeprefix("bucket/"),
        region=arn[3],
        state=_known(answer.get("replicationStatus", ""), ("pending", "completed", "failed")),
        last_update=answer.get("lastSuccessfulReplicatedUpdate", {}).get("timestamp"),
        failure=answer.get("failureMessage"),
    )


def _read_status(client: Any, bucket: str, namespace: str, table: str) -> MaintenanceStatus:
    names = {"tableBucketARN": bucket, "namespace": namespace, "name": table}
    problems: list[str] = []

    def optional(what: str, ask: Callable[[], Answer]) -> Answer | None:
        """Ask for a detail. One that is refused must not hide the others."""
        try:
            return ask()
        except (BotoCoreError, ClientError) as exc:
            if _is_missing(exc):
                return {}
            logger.warning("S3 Tables, %s: %s", what, type(exc).__name__)
            problems.append(f"{what} could not be read: {explain(exc)}")
            return None

    try:
        table_arn = client.get_table(**names)["tableARN"]
        status = client.get_table_maintenance_job_status(**names)["status"]
    except ClientError as exc:
        if _is_missing(exc):
            raise NotFoundError("There is no such table in S3 Tables") from None
        raise

    own = optional(
        "The settings of the table", lambda: client.get_table_maintenance_configuration(**names)
    )
    # File cleanup is set for the whole bucket.
    shared = optional(
        "The settings of the bucket",
        lambda: client.get_table_bucket_maintenance_configuration(tableBucketARN=bucket),
    )
    storage = optional("The storage class", lambda: client.get_table_storage_class(**names))
    # AWS answers "not found" when there is no replication.
    replication = optional(
        "Replication", lambda: client.get_table_replication_status(tableArn=table_arn)
    )
    return MaintenanceStatus(
        jobs=_read_jobs(
            status,
            {**(own or {}).get("configuration", {}), **(shared or {}).get("configuration", {})},
        ),
        storage_class=(storage or {}).get("storageClassConfiguration", {}).get("storageClass"),
        replicas=None
        if replication is None
        else [_read_replica(each) for each in replication.get("destinations", [])],
        problems=problems,
    )


async def get_maintenance(catalog: str, namespace: Sequence[str], table: str) -> MaintenanceStatus:
    """Return what AWS does for a table, and whether it works.

    Raises:
        ConnectionFailedError: AWS can't be reached or refuses.
        NotFoundError: There is no such table, or the catalog is not one of S3 Tables.
    """

    def work() -> MaintenanceStatus:
        kind, properties = properties_of(catalog)
        if kind != "s3tables":
            raise NotFoundError("This table is not in S3 Tables")
        bucket = _BUCKET.fullmatch(str(properties.get("warehouse", "")))
        if bucket is None:
            raise ConnectionFailedError("The catalog's warehouse is not the ARN of a table bucket")
        # Namespaces have a single level in S3 Tables.
        return _read_status(_client(bucket[1]), bucket[0], ".".join(namespace), table)

    return await call(f"Maintenance in {catalog}", work)
