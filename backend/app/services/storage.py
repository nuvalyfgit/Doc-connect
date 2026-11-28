"""Where verification documents live (task P0-12).

The documents here are government IDs, degree certificates and DigiLocker
registration certificates. They were written to a local `./uploads` directory, and
the host mounted no disk there — so every redeploy permanently destroyed every doctor's
evidence, while the database kept rows pointing at files that no longer existed.

Two backends behind one interface:

  s3     when S3_BUCKET is set. Private bucket, server-side encryption, and reads go
         through a presigned URL so the object is never public.
  local  a directory on disk. Development only; `check_production_config` refuses to
         boot a protected environment that is still using it.

Keys are opaque (`uuid4().hex + ext`) and never derived from the uploaded filename, so
a hostile name cannot escape the prefix or collide with another doctor's document.
"""

import asyncio
import logging
from pathlib import Path

from app.config import get_settings

log = logging.getLogger("docconnect.storage")
settings = get_settings()

# A document is private medical evidence; links must be short-lived.
DEFAULT_URL_TTL_SECONDS = 900


class StorageError(RuntimeError):
    pass


def backend() -> str:
    return "s3" if settings.s3_bucket else "local"


# ---------------------------------------------------------------- local


def _local_dir() -> Path:
    d = Path(settings.upload_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


async def _local_put(key: str, data: bytes, content_type: str) -> None:
    # to_thread: this is blocking disk I/O called from an async endpoint (task P0-13).
    await asyncio.to_thread((_local_dir() / key).write_bytes, data)


async def _local_get(key: str) -> bytes:
    path = _local_dir() / key
    if not path.exists():
        raise StorageError(f"missing object: {key}")
    return await asyncio.to_thread(path.read_bytes)


async def _local_delete(key: str) -> None:
    await asyncio.to_thread((_local_dir() / key).unlink, True)


def _local_exists(key: str) -> bool:
    return (_local_dir() / key).exists()


# ---------------------------------------------------------------- s3


def _s3_client():
    try:
        import boto3
        from botocore.config import Config
    except ImportError as e:  # pragma: no cover
        raise StorageError(
            "S3_BUCKET is set but boto3 is not installed. Add boto3 to requirements.txt."
        ) from e
    return boto3.client(
        "s3",
        region_name=settings.s3_region or None,
        endpoint_url=settings.s3_endpoint_url or None,
        config=Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"}),
    )


def _s3_key(key: str) -> str:
    prefix = settings.s3_prefix.strip("/")
    return f"{prefix}/{key}" if prefix else key


async def _s3_put(key: str, data: bytes, content_type: str) -> None:
    def _put():
        _s3_client().put_object(
            Bucket=settings.s3_bucket,
            Key=_s3_key(key),
            Body=data,
            ContentType=content_type or "application/octet-stream",
            # Encrypted at rest, and never served inline from the bucket itself.
            ServerSideEncryption="AES256",
            ContentDisposition="attachment",
        )

    await asyncio.to_thread(_put)


async def _s3_get(key: str) -> bytes:
    def _get():
        obj = _s3_client().get_object(Bucket=settings.s3_bucket, Key=_s3_key(key))
        return obj["Body"].read()

    try:
        return await asyncio.to_thread(_get)
    except Exception as e:
        raise StorageError(f"could not read {key}: {e}") from e


async def _s3_delete(key: str) -> None:
    await asyncio.to_thread(lambda: _s3_client().delete_object(Bucket=settings.s3_bucket, Key=_s3_key(key)))


# ---------------------------------------------------------------- public interface


async def put(key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
    if backend() == "s3":
        await _s3_put(key, data, content_type)
    else:
        await _local_put(key, data, content_type)


async def get(key: str) -> bytes:
    return await (_s3_get(key) if backend() == "s3" else _local_get(key))


async def delete(key: str) -> None:
    if backend() == "s3":
        await _s3_delete(key)
    else:
        await _local_delete(key)


async def direct_url(key: str, filename: str, ttl: int = DEFAULT_URL_TTL_SECONDS) -> str | None:
    """A short-lived presigned URL, so large files stream from S3 rather than through
    the API. None on the local backend, where the caller must serve the bytes itself.
    """
    if backend() != "s3":
        return None

    def _sign():
        return _s3_client().generate_presigned_url(
            "get_object",
            Params={
                "Bucket": settings.s3_bucket,
                "Key": _s3_key(key),
                "ResponseContentDisposition": f'inline; filename="{filename}"',
            },
            ExpiresIn=ttl,
        )

    try:
        return await asyncio.to_thread(_sign)
    except Exception as e:
        log.warning("could not presign %s, falling back to streaming: %s", key, e)
        return None


async def exists(key: str) -> bool:
    if backend() != "s3":
        return _local_exists(key)

    def _head():
        try:
            _s3_client().head_object(Bucket=settings.s3_bucket, Key=_s3_key(key))
            return True
        except Exception:
            return False

    return await asyncio.to_thread(_head)
