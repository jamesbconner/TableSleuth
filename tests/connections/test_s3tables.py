"""Tests for the maintenance status of S3 Tables.

The answers have the shape that AWS gave for real tables. botocore checks them, and the requests,
against its description of the service.
"""

from datetime import UTC, datetime

import pytest
from botocore.stub import Stubber

from tablesleuth.services.connections import (
    ConnectionFailedError,
    NotFoundError,
    errors,
    get_maintenance,
    s3tables,
)

BUCKET = "arn:aws:s3tables:eu-west-1:123456789012:bucket/lake"
TABLE = f"{BUCKET}/table/b1c57e1b"
NAMES = {"tableBucketARN": BUCKET, "namespace": "sales", "name": "orders"}
RUN = datetime(2026, 12, 29, 23, 55, tzinfo=UTC)

JOBS = {
    "icebergCompaction": {"status": "Successful", "lastRunTimestamp": RUN},
    "icebergSnapshotManagement": {
        "status": "Failed",
        "lastRunTimestamp": RUN,
        "failureMessage": "User defined tags are not supported",
    },
    "icebergUnreferencedFileRemoval": {"status": "Not_Yet_Run"},
}


@pytest.fixture
def aws(monkeypatch, aws_keys, catalog_file):
    """Answer the requests in the order in which they are made."""
    catalog_file(
        "catalog:\n"
        "  lake:\n    type: rest\n    uri: https://s3tables.eu-west-1.amazonaws.com/iceberg\n"
        f"    warehouse: {BUCKET}\n    rest.signing-name: s3tables\n"
        "  wrong:\n    type: rest\n    uri: https://s3tables.eu-west-1.amazonaws.com/iceberg\n"
        "    warehouse: s3://lake\n    rest.signing-name: s3tables\n"
        "  glue:\n    type: glue\n"
    )
    stubs = []
    make_client = s3tables._client

    def stubbed_client(region):
        assert region == "eu-west-1"  # the bucket's, not the one in the settings
        client = make_client(region)
        stub = Stubber(client)
        stub.activate()
        for operation, answer, sent in answers:
            if isinstance(answer, str):
                stub.add_client_error(operation, answer, "123456789012", expected_params=sent)
            else:
                stub.add_response(operation, answer, sent)
        stubs.append(stub)
        return client

    answers = []
    monkeypatch.setattr(s3tables, "_client", stubbed_client)
    yield answers
    for stub in stubs:
        stub.assert_no_pending_responses()


def _table(jobs=JOBS):
    now = datetime.now(UTC)
    table = {
        "name": "orders",
        "type": "customer",
        "tableARN": TABLE,
        "namespace": ["sales"],
        "versionToken": "v",
        "warehouseLocation": "s3://x--table-s3",
        "createdAt": now,
        "createdBy": "123456789012",
        "modifiedAt": now,
        "modifiedBy": "123456789012",
        "ownerAccountId": "123456789012",
        "format": "ICEBERG",
    }
    return [
        ("get_table", table, NAMES),
        ("get_table_maintenance_job_status", {"tableARN": TABLE, "status": jobs}, NAMES),
    ]


def _settings():
    compaction = {"targetFileSizeMB": 512, "strategy": "auto"}
    snapshots = {"minSnapshotsToKeep": 1, "maxSnapshotAgeHours": 120}
    files = {"unreferencedDays": 3, "nonCurrentDays": 10}

    def enabled(name, settings):
        return {name: {"status": "enabled", "settings": {name: settings}}}

    own = {
        **enabled("icebergCompaction", compaction),
        **enabled("icebergSnapshotManagement", snapshots),
    }
    shared = enabled("icebergUnreferencedFileRemoval", files)
    return [
        (
            "get_table_maintenance_configuration",
            {"tableARN": TABLE, "configuration": own},
            NAMES,
        ),
        (
            "get_table_bucket_maintenance_configuration",
            {"tableBucketARN": BUCKET, "configuration": shared},
            {"tableBucketARN": BUCKET},
        ),
        (
            "get_table_storage_class",
            {"storageClassConfiguration": {"storageClass": "INTELLIGENT_TIERING"}},
            NAMES,
        ),
    ]


async def test_jobs_with_their_settings(aws):
    aws += [*_table(), *_settings()]
    aws.append(("get_table_replication_status", "NotFoundException", {"tableArn": TABLE}))
    status = await get_maintenance("lake", ["sales"], "orders")

    compaction, snapshots, files = status.jobs
    assert (compaction.kind, compaction.state, compaction.last_run) == (
        "compaction",
        "successful",
        RUN,
    )
    assert compaction.settings == {"targetFileSizeMB": 512, "strategy": "auto"}
    assert (snapshots.kind, snapshots.state) == ("snapshots", "failed")
    assert snapshots.failure == "User defined tags are not supported"
    assert (files.kind, files.state, files.last_run) == ("files", "not_yet_run", None)
    assert files.settings == {"unreferencedDays": 3, "nonCurrentDays": 10}
    assert status.storage_class == "INTELLIGENT_TIERING"
    assert (status.replicas, status.problems) == ([], [])


async def test_replicas(aws):
    def copy(name, **more):
        arn = f"arn:aws:s3tables:us-west-2:123456789012:bucket/{name}"
        return {"destinationTableBucketArn": arn, **more}

    destinations = [
        copy(
            "good",
            replicationStatus="completed",
            lastSuccessfulReplicatedUpdate={"metadataLocation": "s3://x", "timestamp": RUN},
        ),
        copy("bad", replicationStatus="failed", failureMessage="No access to the key"),
    ]
    aws += [*_table(), *_settings()]
    aws.append(
        (
            "get_table_replication_status",
            {"sourceTableArn": TABLE, "destinations": destinations},
            {"tableArn": TABLE},
        )
    )
    good, bad = (await get_maintenance("lake", ["sales"], "orders")).replicas
    assert (good.bucket, good.region, good.state) == ("good", "us-west-2", "completed")
    assert good.last_update == RUN
    assert (bad.state, bad.failure, bad.last_update) == ("failed", "No access to the key", None)


async def test_a_refused_detail_is_named_and_the_rest_is_shown(aws):
    aws += [*_table({"icebergCompaction": {"status": "Paused"}}), *_settings()[:2]]
    aws.append(("get_table_storage_class", "AccessDeniedException", NAMES))
    aws.append(("get_table_replication_status", "AccessDeniedException", {"tableArn": TABLE}))
    status = await get_maintenance("lake", ["sales"], "orders")
    # Neither a state that is new nor a job that is missing may look like a good one.
    assert [job.state for job in status.jobs] == ["unknown"] * 3
    assert (status.storage_class, status.replicas) == (None, None)
    assert status.problems == [
        f"The storage class could not be read: {errors.NO_PERMISSION}",
        f"Replication could not be read: {errors.NO_PERMISSION}",
    ]


@pytest.mark.parametrize(
    ("code", "error", "message"),
    [
        ("NotFoundException", NotFoundError, "no such table"),
        ("AccessDeniedException", ConnectionFailedError, errors.NO_PERMISSION),
    ],
)
async def test_a_table_that_cannot_be_asked_about(aws, code, error, message):
    aws.append(("get_table", code, NAMES))
    with pytest.raises(error, match=message):
        await get_maintenance("lake", ["sales"], "orders")


async def test_other_catalogs_have_no_maintenance(aws):
    with pytest.raises(NotFoundError, match="not in S3 Tables"):
        await get_maintenance("glue", ["sales"], "orders")
    with pytest.raises(ConnectionFailedError, match="not the ARN"):
        await get_maintenance("wrong", ["sales"], "orders")
