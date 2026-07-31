"""Thin S3 wrapper around the docker-compose MinIO service.

Backs the consumer dashboards' "My Artifacts" area: toy-box tool outputs and
extracted attachment text are stored as objects here, with metadata rows in
``runtime.chat_artifact``. boto3 is synchronous, so every call is pushed
through ``asyncio.to_thread`` to keep the event loop free.
"""

import asyncio
from functools import lru_cache

from app.core.config import get_settings
from app.core.logger import get_logger

logger = get_logger("CORE/OBJECT_STORE")


class ObjectStoreError(RuntimeError):
    """The object store is unreachable or the operation failed."""


@lru_cache(maxsize=1)
def _client():
    import boto3
    from botocore.client import Config as BotoConfig

    settings = get_settings()
    # Path-style addressing: MinIO does not resolve bucket-subdomain hosts.
    return boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint_url,
        aws_access_key_id=settings.minio_access_key,
        aws_secret_access_key=settings.minio_secret_key,
        region_name="us-east-1",
        config=BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 2},
        ),
    )


def _put_sync(key: str, payload: bytes, mime: str) -> None:
    from botocore.exceptions import BotoCoreError, ClientError

    settings = get_settings()
    bucket = settings.minio_artifacts_bucket
    client = _client()
    try:
        try:
            client.head_bucket(Bucket=bucket)
        except ClientError:
            client.create_bucket(Bucket=bucket)
        client.put_object(Bucket=bucket, Key=key, Body=payload, ContentType=mime)
    except (BotoCoreError, ClientError) as exc:
        raise ObjectStoreError(f"put '{key}' failed: {exc}") from exc


def _get_sync(key: str) -> bytes:
    from botocore.exceptions import BotoCoreError, ClientError

    settings = get_settings()
    try:
        obj = _client().get_object(Bucket=settings.minio_artifacts_bucket, Key=key)
        return obj["Body"].read()
    except (BotoCoreError, ClientError) as exc:
        raise ObjectStoreError(f"get '{key}' failed: {exc}") from exc


def _delete_sync(key: str) -> None:
    from botocore.exceptions import BotoCoreError, ClientError

    settings = get_settings()
    try:
        _client().delete_object(Bucket=settings.minio_artifacts_bucket, Key=key)
    except (BotoCoreError, ClientError) as exc:
        raise ObjectStoreError(f"delete '{key}' failed: {exc}") from exc


async def put_object(key: str, payload: bytes, mime: str) -> None:
    await asyncio.to_thread(_put_sync, key, payload, mime)


async def get_object(key: str) -> bytes:
    return await asyncio.to_thread(_get_sync, key)


async def delete_object(key: str) -> None:
    await asyncio.to_thread(_delete_sync, key)
