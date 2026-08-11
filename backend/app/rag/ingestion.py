"""Ingestion pipeline for every connector vendor in the registry.

Per-vendor fetchers yield ``IngestItem`` records carrying an
``ExtractResult`` (text + segments + parser-derived metadata) and a
``source_metadata`` dict with storage-level attributes. The shared core
loop then chunks, embeds, stores vectors, and populates
``Document.metadata_`` / ``Chunk.metadata_`` with three merged layers
(source / content / derived). New vendors plug in by adding a fetcher
and an entry in ``_FETCHERS``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.data_connectors import get_data_connector_spec
from ..core.secrets_vault import get_secret
from ..ingestion.extractors import Extractor
from ..llm.base import EmbeddingClient
from ..llm.factory import build_embedding_client
from ..llm.tokenizers import Tokenizer, get_tokenizer_for
from ..ingestion.logs import fetch_event
from ..orm.models.data import DataConnector, DataSource
from ..orm.repository import database as repo
from . import splitters as _splitters  # noqa: F401  # side-effect: register built-ins
from .extractors import (
    ExtractorError,
    guess_mime,
)
from .metadata import ExtractResult, Segment

from app.core.logger import get_logger
logger = get_logger("RAG/INGESTION")


@dataclass
class IngestItem:
    source_uri: str
    original_filename: str | None
    doc_type: str
    extract_result: ExtractResult
    source_hash: str
    source_metadata: dict = field(default_factory=dict)


@dataclass
class RawItem:
    """Bytes-shaped iteration unit for non-text pipelines (e.g. tabular).

    Mirrors the listing/pagination logic of the text fetchers but skips
    extraction — pipelines that consume structured bytes (CSV, XLSX) parse
    them themselves rather than going through the rag Extractor.
    """
    source_uri: str
    original_filename: str
    data: bytes
    source_hash: str
    source_metadata: dict = field(default_factory=dict)


Fetcher = Callable[
    [DataSource, DataConnector, dict, Extractor], AsyncIterator[IngestItem],
]
BytesFetcher = Callable[[DataSource, DataConnector, dict], AsyncIterator[RawItem]]


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _cfg(obj: object) -> dict:
    cfg = getattr(obj, "config", None)
    return cfg if isinstance(cfg, dict) else {}


def _as_list(value: object) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []


def _resolve_local_path(base_path: str, target_path: str) -> Path:
    """Join a data source path onto the connector base path.

    A leading slash on the target path is treated as "relative to the base
    path" rather than as an absolute path, so `/docs` under base `/data`
    resolves to `/data/docs`. Without a base path the target is used as-is.
    """
    if not base_path:
        return Path(target_path)
    return Path(base_path) / target_path.lstrip("/\\")


def _filter_ext(name: str, include: list[str], exclude: list[str]) -> bool:
    ext = Path(name).suffix.lower().lstrip(".")
    inc = {e.lower().lstrip(".") for e in include if e}
    exc = {e.lower().lstrip(".") for e in exclude if e}
    if inc and ext not in inc:
        return False
    if exc and ext in exc:
        return False
    return True


def _drop_empty(data: dict) -> dict:
    return {k: v for k, v in data.items() if v not in (None, "", [], {})}


def _iso(value) -> str | None:
    if value is None:
        return None
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)


def _load_connector_config(connector: DataConnector) -> dict:
    """Merge the connector's stored config with any vault-held secret fields."""
    merged = dict(connector.config or {}) if isinstance(connector.config, dict) else {}
    spec = get_data_connector_spec(connector.vendor)
    secret_fields = {
        f["key"]
        for f in (
            spec.get("required_credentials_fields", [])
            + spec.get("optional_credentials_fields", [])
        )
        if f.get("field_type") in {"password", "json"}
    }
    for key in secret_fields:
        value = get_secret(f"data_connector.{connector.id}.{key}")
        if value is not None:
            merged[key] = value
    return merged


async def _resolve_chunker(
    db: AsyncSession,
    ingestion_config: dict,
    embed_client: EmbeddingClient,
    embed_provider_id: uuid.UUID,
) -> tuple[dict, EmbeddingClient | None, uuid.UUID | None, Tokenizer | None, uuid.UUID | None]:
    """Return (config, embed_client, embedder_id, tokenizer, tokenizer_id).

    Reads ``IngestionConfig.config.chunker``. If absent, defaults to a character
    window of size 1000 / overlap 150. Auto-binds the tokenizer (for
    ``strategy=token``) and embedding client (for ``strategy=semantic``)
    to the ingestion's default embedder unless the chunker config supplies
    an explicit provider-id override.
    """
    chunker_cfg = dict(ingestion_config.get("chunker") or {})
    if not chunker_cfg:
        chunker_cfg = {"strategy": "character", "size": 1000, "overlap": 150}

    strategy = chunker_cfg.get("strategy", "character")
    chunk_embed_client: EmbeddingClient | None = None
    chunk_embedder_id: uuid.UUID | None = None
    tokenizer: Tokenizer | None = None
    tokenizer_provider_id: uuid.UUID | None = None

    if strategy == "semantic":
        override_id = chunker_cfg.get("embedding_provider_id")
        if override_id:
            chunk_embed_client, chunk_embedder_id = await _build_embedder_by_id(
                db, uuid.UUID(str(override_id)),
            )
        else:
            chunk_embed_client, chunk_embedder_id = embed_client, embed_provider_id

    if strategy == "token":
        override_id = chunker_cfg.get("tokenizer_provider_id") or embed_provider_id
        tokenizer, tokenizer_provider_id = await _build_tokenizer_by_id(
            db, uuid.UUID(str(override_id)),
        )

    return chunker_cfg, chunk_embed_client, chunk_embedder_id, tokenizer, tokenizer_provider_id


async def _build_embedder_by_id(
    db: AsyncSession, provider_id: uuid.UUID,
) -> tuple[EmbeddingClient, uuid.UUID]:
    provider = await repo.get_embedding_provider_by_id(db, provider_id)
    if provider is None:
        raise ValueError(f"EmbeddingProvider {provider_id} not found")
    if not provider.is_activated:
        raise ValueError(f"EmbeddingProvider {provider_id} is not activated")
    return build_embedding_client(provider), provider.id


async def _build_tokenizer_by_id(
    db: AsyncSession, provider_id: uuid.UUID,
) -> tuple[Tokenizer, uuid.UUID]:
    provider = await repo.get_embedding_provider_by_id(db, provider_id)
    if provider is None:
        raise ValueError(f"EmbeddingProvider {provider_id} not found")
    return get_tokenizer_for(provider), provider.id


def _resolved_chunker_config(
    chunker_cfg: dict,
    chunk_embedder_id: uuid.UUID | None,
    tokenizer_provider_id: uuid.UUID | None,
) -> dict:
    out: dict = {"strategy": chunker_cfg.get("strategy", "character")}
    for k in ("size", "overlap", "separators", "language", "breakpoint_percentile"):
        if k in chunker_cfg:
            out[k] = chunker_cfg[k]
    if chunk_embedder_id is not None:
        out["embedding_provider_id"] = str(chunk_embedder_id)
    if tokenizer_provider_id is not None:
        out["tokenizer_provider_id"] = str(tokenizer_provider_id)
    return out


async def _resolve_embedder(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> tuple[EmbeddingClient, uuid.UUID]:
    """Resolve the embedder for ingestion.

    Reads ``Ingestion.embedding_provider_id`` directly. Raises if the FK is
    null or the referenced EmbeddingProvider is missing / deactivated.
    """
    ingestion = await repo.get_ingestion_by_id(db, ingestion_id)
    if ingestion is None:
        raise ValueError(f"Ingestion not found: {ingestion_id}")
    if ingestion.embedding_provider_id is None:
        raise ValueError(
            f"Ingestion {ingestion_id} has no embedding_provider_id. "
            f"PATCH /ingestions/{ingestion_id} with embedding_provider_id set."
        )

    provider = await repo.get_embedding_provider_by_id(db, ingestion.embedding_provider_id)
    if provider is None:
        raise ValueError(
            f"Ingestion.embedding_provider_id {ingestion.embedding_provider_id} "
            f"references a non-existent EmbeddingProvider"
        )
    if not provider.is_activated:
        raise ValueError(
            f"Default embedding provider {provider.id} is not activated"
        )
    return build_embedding_client(provider), provider.id


# ---------------------------------------------------------------------------
# Vendor fetchers
# ---------------------------------------------------------------------------

async def _fetch_local(
    ds: DataSource, connector: DataConnector, cc: dict, extractor: Extractor,
) -> AsyncIterator[IngestItem]:
    ds_cfg = _cfg(ds)
    base_path = str(cc.get("base_path") or "")
    target_path = str(ds_cfg.get("path") or "")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    raw_path = _resolve_local_path(base_path, target_path)
    logger.log(f"local: scanning path={raw_path} recursive={recursive} include={include} exclude={exclude}")
    fetch_event(
        "source_scan",
        f"Scanning local path {raw_path} (recursive={recursive})",
    )

    if raw_path.is_file():
        candidates: list[Path] = [raw_path]
    elif not raw_path.exists():
        logger.log(f"local: path does not exist: {raw_path}")
        fetch_event("source_scan", f"Path does not exist: {raw_path}", status="error")
        return
    else:
        walker = raw_path.rglob("*") if recursive else raw_path.iterdir()
        candidates = [p for p in walker if p.is_file()]
    logger.log(f"local: {len(candidates)} file(s) found under {raw_path}")
    fetch_event("list_files", f"Found {len(candidates)} file(s) under {raw_path}")

    for p in candidates:
        if not _filter_ext(p.name, include, exclude):
            logger.log(f"local: filter-excluded {p}")
            fetch_event("filter_excluded", f"Excluded by file-type filter: {p.name}", status="skipped")
            continue
        try:
            result = extractor.from_path(p)
        except ExtractorError as exc:
            logger.log(f"local: extract failed for {p}: {exc}")
            fetch_event("extract_failed", f"Extract failed for {p.name}: {exc}", status="error")
            continue
        fetch_event("download", f"Read file {p.name}")
        stat = p.stat()
        yield IngestItem(
            source_uri=str(p),
            original_filename=p.name,
            doc_type=guess_mime(p),
            extract_result=result,
            source_hash=_hash_text(result.full_text),
            source_metadata={
                "vendor": "local_filesystem",
                "size": stat.st_size,
                "mtime": _iso_ts(stat.st_mtime),
                "ctime": _iso_ts(stat.st_ctime),
            },
        )


async def _fetch_s3(
    ds: DataSource, connector: DataConnector, cc: dict, extractor: Extractor,
) -> AsyncIterator[IngestItem]:
    import boto3

    ds_cfg = _cfg(ds)
    bucket = str(ds_cfg.get("bucket") or "")
    prefix = str(ds_cfg.get("prefix") or "").lstrip("/")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    client = boto3.client(
        "s3",
        aws_access_key_id=cc.get("access_key_id"),
        aws_secret_access_key=cc.get("secret_access_key"),
        aws_session_token=cc.get("session_token"),
        region_name=cc.get("region"),
    )

    kwargs: dict = {"Bucket": bucket}
    if prefix:
        kwargs["Prefix"] = prefix if prefix.endswith("/") else f"{prefix}/"
    if not recursive:
        kwargs["Delimiter"] = "/"
    logger.log(f"s3: listing bucket={bucket} prefix={kwargs.get('Prefix','')} recursive={recursive}")
    fetch_event(
        "source_scan",
        f"Listing s3://{bucket}/{kwargs.get('Prefix','')} (recursive={recursive})",
    )

    yielded = 0
    for page in client.get_paginator("list_objects_v2").paginate(**kwargs):
        for obj in page.get("Contents") or []:
            key = obj["Key"]
            if key.endswith("/") or not _filter_ext(key, include, exclude):
                if not key.endswith("/"):
                    fetch_event("filter_excluded", f"Excluded by file-type filter: {key}", status="skipped")
                continue
            logger.log(f"s3: downloading s3://{bucket}/{key}")
            fetch_event("download", f"Downloading s3://{bucket}/{key}")
            resp = client.get_object(Bucket=bucket, Key=key)
            body = resp["Body"].read()
            try:
                result = extractor.from_bytes(key, body)
            except ExtractorError as exc:
                logger.log(f"s3: extract failed for s3://{bucket}/{key}: {exc}")
                fetch_event("extract_failed", f"Extract failed for s3://{bucket}/{key}: {exc}", status="error")
                continue
            yielded += 1
            yield IngestItem(
                source_uri=f"s3://{bucket}/{key}",
                original_filename=Path(key).name,
                doc_type=guess_mime(Path(key)),
                extract_result=result,
                source_hash=_hash_bytes(body),
                source_metadata=_drop_empty({
                    "vendor": "s3",
                    "bucket": bucket,
                    "key": key,
                    "etag": (resp.get("ETag") or "").strip('"'),
                    "last_modified": _iso(resp.get("LastModified")),
                    "content_type": resp.get("ContentType"),
                    "content_length": resp.get("ContentLength"),
                    "storage_class": resp.get("StorageClass"),
                    "version_id": resp.get("VersionId"),
                    "user_metadata": resp.get("Metadata") or {},
                }),
            )
    logger.log(f"s3: yielded {yielded} item(s) from bucket={bucket}")
    fetch_event("list_files", f"Fetched {yielded} object(s) from bucket {bucket}")


async def _fetch_gcs(
    ds: DataSource, connector: DataConnector, cc: dict, extractor: Extractor,
) -> AsyncIterator[IngestItem]:
    try:
        from google.cloud import storage
        from google.oauth2 import service_account
    except ImportError as exc:
        raise ExtractorError(
            "google-cloud-storage is not installed; add it to backend requirements"
        ) from exc

    ds_cfg = _cfg(ds)
    bucket_name = str(ds_cfg.get("bucket") or "")
    prefix = str(ds_cfg.get("prefix") or "").lstrip("/")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    sa_raw = cc.get("service_account_json")
    sa_info = json.loads(sa_raw) if isinstance(sa_raw, str) else (sa_raw or {})
    creds = service_account.Credentials.from_service_account_info(sa_info)
    project_id = cc.get("project_id") or sa_info.get("project_id")
    client = storage.Client(project=project_id, credentials=creds)

    delimiter = None if recursive else "/"
    logger.log(f"gcs: listing bucket={bucket_name} prefix={prefix} recursive={recursive}")
    fetch_event(
        "source_scan",
        f"Listing gs://{bucket_name}/{prefix} (recursive={recursive})",
    )
    yielded = 0
    for blob in client.list_blobs(bucket_name, prefix=prefix or None, delimiter=delimiter):
        name = blob.name or ""
        if not name or name.endswith("/") or not _filter_ext(name, include, exclude):
            if name and not name.endswith("/"):
                fetch_event("filter_excluded", f"Excluded by file-type filter: {name}", status="skipped")
            continue
        logger.log(f"gcs: downloading gs://{bucket_name}/{name}")
        fetch_event("download", f"Downloading gs://{bucket_name}/{name}")
        data = blob.download_as_bytes()
        try:
            result = extractor.from_bytes(name, data)
        except ExtractorError as exc:
            logger.log(f"gcs: extract failed for gs://{bucket_name}/{name}: {exc}")
            fetch_event("extract_failed", f"Extract failed for gs://{bucket_name}/{name}: {exc}", status="error")
            continue
        yielded += 1
        yield IngestItem(
            source_uri=f"gs://{bucket_name}/{name}",
            original_filename=Path(name).name,
            doc_type=guess_mime(Path(name)),
            extract_result=result,
            source_hash=_hash_bytes(data),
            source_metadata=_drop_empty({
                "vendor": "gcs",
                "bucket": bucket_name,
                "name": name,
                "etag": getattr(blob, "etag", None),
                "md5_hash": getattr(blob, "md5_hash", None),
                "content_type": getattr(blob, "content_type", None),
                "size": getattr(blob, "size", None),
                "time_created": _iso(getattr(blob, "time_created", None)),
                "updated": _iso(getattr(blob, "updated", None)),
                "user_metadata": getattr(blob, "metadata", None) or {},
            }),
        )
    logger.log(f"gcs: yielded {yielded} item(s) from bucket={bucket_name}")
    fetch_event("list_files", f"Fetched {yielded} object(s) from bucket {bucket_name}")


async def _fetch_azure_datalake(
    ds: DataSource, connector: DataConnector, cc: dict, extractor: Extractor,
) -> AsyncIterator[IngestItem]:
    from azure.storage.blob import BlobServiceClient

    ds_cfg = _cfg(ds)
    account = str(cc.get("account_name") or "")
    account_key = cc.get("account_key")
    filesystem = str(ds_cfg.get("filesystem") or "")
    prefix = str(ds_cfg.get("path_prefix") or "")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    service = BlobServiceClient(
        account_url=f"https://{account}.blob.core.windows.net",
        credential=account_key,
    )
    container = service.get_container_client(filesystem)

    name_starts = prefix if (not prefix or prefix.endswith("/")) else f"{prefix}/"
    logger.log(f"azure: listing account={account} filesystem={filesystem} prefix={name_starts} recursive={recursive}")
    fetch_event(
        "source_scan",
        f"Listing Azure {account}/{filesystem}/{name_starts} (recursive={recursive})",
    )
    blob_iter = (
        container.list_blobs(name_starts_with=name_starts or None)
        if recursive
        else container.walk_blobs(name_starts_with=name_starts or None, delimiter="/")
    )
    yielded = 0
    for b in blob_iter:
        name = getattr(b, "name", "") or ""
        if not name or name.endswith("/") or not _filter_ext(name, include, exclude):
            if name and not name.endswith("/"):
                fetch_event("filter_excluded", f"Excluded by file-type filter: {name}", status="skipped")
            continue
        logger.log(f"azure: downloading {filesystem}/{name}")
        fetch_event("download", f"Downloading {filesystem}/{name}")
        blob_client = container.get_blob_client(name)
        data = blob_client.download_blob().readall()
        try:
            result = extractor.from_bytes(name, data)
        except ExtractorError as exc:
            logger.log(f"azure: extract failed for {filesystem}/{name}: {exc}")
            fetch_event("extract_failed", f"Extract failed for {filesystem}/{name}: {exc}", status="error")
            continue
        try:
            props = blob_client.get_blob_properties()
            cs = getattr(props, "content_settings", None)
            source_meta = _drop_empty({
                "vendor": "azure_datalake",
                "account": account,
                "filesystem": filesystem,
                "name": name,
                "etag": getattr(props, "etag", None),
                "size": getattr(props, "size", None),
                "creation_time": _iso(getattr(props, "creation_time", None)),
                "last_modified": _iso(getattr(props, "last_modified", None)),
                "content_type": getattr(cs, "content_type", None) if cs else None,
                "user_metadata": getattr(props, "metadata", None) or {},
            })
        except Exception as exc:  # noqa: BLE001
            logger.log(f"azure: get_blob_properties failed for {name}: {exc}")
            source_meta = {"vendor": "azure_datalake", "account": account,
                           "filesystem": filesystem, "name": name}
        yielded += 1
        yield IngestItem(
            source_uri=f"abfss://{filesystem}@{account}.dfs.core.windows.net/{name}",
            original_filename=Path(name).name,
            doc_type=guess_mime(Path(name)),
            extract_result=result,
            source_hash=_hash_bytes(data),
            source_metadata=source_meta,
        )
    logger.log(f"azure: yielded {yielded} item(s) from {account}/{filesystem}")
    fetch_event("list_files", f"Fetched {yielded} blob(s) from {account}/{filesystem}")


async def _fetch_confluence(
    ds: DataSource, connector: DataConnector, cc: dict, extractor: Extractor,
) -> AsyncIterator[IngestItem]:
    from atlassian import Confluence

    ds_cfg = _cfg(ds)
    base_url = str(cc.get("base_url") or "").rstrip("/")
    client = Confluence(
        url=base_url,
        username=cc.get("email"),
        password=cc.get("api_token"),
        cloud=True,
    )

    page_ids = _as_list(ds_cfg.get("page_ids"))
    space_key = ds_cfg.get("space_key")
    expand = "body.storage,version,history,ancestors"

    if page_ids:
        logger.log(f"confluence: fetching {len(page_ids)} page(s) by id")
        fetch_event("source_scan", f"Fetching {len(page_ids)} Confluence page(s) by id from {base_url}")
        pages = (client.get_page_by_id(pid, expand=expand) for pid in page_ids)
    elif space_key:
        logger.log(f"confluence: fetching space={space_key} (limit=500)")
        fetch_event("source_scan", f"Fetching Confluence space '{space_key}' from {base_url}")
        pages = iter(client.get_all_pages_from_space(
            str(space_key), start=0, limit=500, expand=expand,
        ))
    else:
        logger.log("confluence: no page_ids or space_key configured; nothing to fetch")
        fetch_event("source_scan", "No page_ids or space_key configured; nothing to fetch", status="error")
        return

    yielded = 0
    for page in pages:
        if not page:
            continue
        pid = str(page.get("id") or "")
        title = str(page.get("title") or pid)
        html = ((page.get("body") or {}).get("storage") or {}).get("value") or ""
        result = extractor.from_html(html)
        # Confluence's own title outranks any <title> BeautifulSoup may have found.
        result.metadata["title"] = title
        text = result.full_text
        logger.log(f"confluence: page id={pid} title={title!r} chars={len(text)}")
        fetch_event("download", f"Fetched page '{title}' (id={pid}, {len(text)} chars)")

        version = page.get("version") or {}
        history = page.get("history") or {}
        created_by = (history.get("createdBy") or {})
        ancestors = [a.get("title") for a in (page.get("ancestors") or []) if a.get("title")]

        yielded += 1
        yield IngestItem(
            source_uri=f"{base_url}/pages/{pid}",
            original_filename=title,
            doc_type="text/html",
            extract_result=result,
            source_hash=_hash_text(text),
            source_metadata=_drop_empty({
                "vendor": "confluence",
                "base_url": base_url,
                "page_id": pid,
                "title": title,
                "version_number": version.get("number"),
                "version_when": version.get("when"),
                "version_by": (version.get("by") or {}).get("displayName"),
                "created_by": created_by.get("displayName"),
                "created_date": history.get("createdDate"),
                "ancestors": ancestors,
            }),
        )
    logger.log(f"confluence: yielded {yielded} page(s)")
    fetch_event("list_files", f"Fetched {yielded} Confluence page(s)")


def _as_int(value: object, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


async def _fetch_web(
    ds: DataSource, connector: DataConnector, cc: dict, extractor: Extractor,
) -> AsyncIterator[IngestItem]:
    from .web_crawler import CrawlConfig, WebCrawler

    ds_cfg = _cfg(ds)
    urls = _as_list(ds_cfg.get("urls"))
    if not urls:
        logger.log("web: no urls configured; nothing to fetch")
        fetch_event("source_scan", "No urls configured; nothing to fetch", status="error")
        return

    crawl_cfg = CrawlConfig(
        seeds=urls,
        max_depth=max(0, _as_int(ds_cfg.get("max_depth"), 0)),
        max_pages=max(1, _as_int(ds_cfg.get("max_pages"), 200)),
        render_js=bool(ds_cfg.get("render_js", False)),
        include_url_patterns=_as_list(ds_cfg.get("include_url_patterns")),
        exclude_url_patterns=_as_list(ds_cfg.get("exclude_url_patterns")),
        # Connector-level HTTP auth for private sites (Basic or bearer);
        # secret values are vault-injected into cc before this runs.
        username=str(cc.get("username") or ""),
        password=str(cc.get("password") or ""),
        bearer_token=str(cc.get("bearer_token") or ""),
    )
    auth_mode = (
        "bearer" if crawl_cfg.bearer_token
        else "basic" if (crawl_cfg.username or crawl_cfg.password)
        else "none"
    )
    logger.log(
        f"web: crawling {len(urls)} seed(s) max_depth={crawl_cfg.max_depth} "
        f"max_pages={crawl_cfg.max_pages} render_js={crawl_cfg.render_js} "
        f"auth={auth_mode}"
    )
    fetch_event(
        "source_scan",
        f"Crawling {len(urls)} seed url(s) (depth {crawl_cfg.max_depth}, "
        f"render_js={'on' if crawl_cfg.render_js else 'off'})",
    )

    crawler = WebCrawler(
        crawl_cfg,
        on_event=lambda step, message, status: fetch_event(step, message, status=status),
    )

    yielded = 0
    async for page in crawler.crawl():
        url = page.url
        ctype = page.content_type
        logger.log(
            f"web: got {url} depth={page.depth} status={page.status} "
            f"ctype={ctype} bytes={len(page.body)}"
        )
        fetch_event("download", f"Fetched {url} ({page.status}, {ctype}, {len(page.body)} bytes)")

        if page.html is not None:
            result = extractor.from_html(page.html)
            doc_type = "text/html"
        elif ctype.startswith("text/"):
            result = ExtractResult(segments=[Segment(text=page.body.decode("utf-8", errors="replace"))])
            doc_type = ctype
        elif ctype == "application/pdf" or url.lower().endswith(".pdf"):
            try:
                result = extractor.from_bytes(
                    url.rsplit("/", 1)[-1] or "page.pdf", page.body,
                )
            except ExtractorError as exc:
                logger.log(f"web: pdf extract failed for {url}: {exc}")
                fetch_event("extract_failed", f"PDF extract failed for {url}: {exc}", status="error")
                continue
            doc_type = "application/pdf"
        else:
            logger.log(f"web: unsupported content-type '{ctype}' for {url}; skipping")
            fetch_event("filter_excluded", f"Unsupported content-type '{ctype}' for {url}", status="skipped")
            continue

        yielded += 1
        yield IngestItem(
            source_uri=url,
            original_filename=url.rsplit("/", 1)[-1] or url,
            doc_type=doc_type,
            extract_result=result,
            source_hash=_hash_bytes(page.body),
            source_metadata=_drop_empty({
                "vendor": "web",
                "url": url,
                "status_code": page.status,
                "content_type": ctype,
                "content_length": len(page.body),
                "crawl_depth": page.depth,
                "final_url": page.final_url,
            }),
        )
    logger.log(f"web: yielded {yielded} item(s)")
    fetch_event("list_files", f"Fetched {yielded} page(s)")


def _iso_ts(epoch: float) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Bytes-only vendor iteration (used by the tabular pipeline)
# ---------------------------------------------------------------------------

async def _bytes_local(
    ds: DataSource, connector: DataConnector, cc: dict,
) -> AsyncIterator[RawItem]:
    ds_cfg = _cfg(ds)
    base_path = str(cc.get("base_path") or "")
    target_path = str(ds_cfg.get("path") or "")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    raw_path = _resolve_local_path(base_path, target_path)
    if raw_path.is_file():
        candidates: list[Path] = [raw_path]
    elif not raw_path.exists():
        logger.log(f"bytes/local: path does not exist: {raw_path}")
        return
    else:
        walker = raw_path.rglob("*") if recursive else raw_path.iterdir()
        candidates = [p for p in walker if p.is_file()]

    for p in candidates:
        if not _filter_ext(p.name, include, exclude):
            continue
        data = p.read_bytes()
        stat = p.stat()
        yield RawItem(
            source_uri=str(p),
            original_filename=p.name,
            data=data,
            source_hash=_hash_bytes(data),
            source_metadata={
                "vendor": "local_filesystem",
                "size": stat.st_size,
                "mtime": _iso_ts(stat.st_mtime),
            },
        )


async def _bytes_s3(
    ds: DataSource, connector: DataConnector, cc: dict,
) -> AsyncIterator[RawItem]:
    import boto3

    ds_cfg = _cfg(ds)
    bucket = str(ds_cfg.get("bucket") or "")
    prefix = str(ds_cfg.get("prefix") or "").lstrip("/")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    client = boto3.client(
        "s3",
        aws_access_key_id=cc.get("access_key_id"),
        aws_secret_access_key=cc.get("secret_access_key"),
        aws_session_token=cc.get("session_token"),
        region_name=cc.get("region"),
    )

    kwargs: dict = {"Bucket": bucket}
    if prefix:
        kwargs["Prefix"] = prefix if prefix.endswith("/") else f"{prefix}/"
    if not recursive:
        kwargs["Delimiter"] = "/"

    for page in client.get_paginator("list_objects_v2").paginate(**kwargs):
        for obj in page.get("Contents") or []:
            key = obj["Key"]
            if key.endswith("/") or not _filter_ext(key, include, exclude):
                continue
            resp = client.get_object(Bucket=bucket, Key=key)
            body = resp["Body"].read()
            yield RawItem(
                source_uri=f"s3://{bucket}/{key}",
                original_filename=Path(key).name,
                data=body,
                source_hash=_hash_bytes(body),
                source_metadata=_drop_empty({
                    "vendor": "s3",
                    "bucket": bucket,
                    "key": key,
                    "etag": (resp.get("ETag") or "").strip('"'),
                    "last_modified": _iso(resp.get("LastModified")),
                    "content_type": resp.get("ContentType"),
                    "content_length": resp.get("ContentLength"),
                }),
            )


async def _bytes_gcs(
    ds: DataSource, connector: DataConnector, cc: dict,
) -> AsyncIterator[RawItem]:
    try:
        from google.cloud import storage
        from google.oauth2 import service_account
    except ImportError as exc:
        raise ExtractorError(
            "google-cloud-storage is not installed; add it to backend requirements"
        ) from exc

    ds_cfg = _cfg(ds)
    bucket_name = str(ds_cfg.get("bucket") or "")
    prefix = str(ds_cfg.get("prefix") or "").lstrip("/")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    sa_raw = cc.get("service_account_json")
    sa_info = json.loads(sa_raw) if isinstance(sa_raw, str) else (sa_raw or {})
    creds = service_account.Credentials.from_service_account_info(sa_info)
    project_id = cc.get("project_id") or sa_info.get("project_id")
    client = storage.Client(project=project_id, credentials=creds)
    delimiter = None if recursive else "/"

    for blob in client.list_blobs(bucket_name, prefix=prefix or None, delimiter=delimiter):
        name = blob.name or ""
        if not name or name.endswith("/") or not _filter_ext(name, include, exclude):
            continue
        data = blob.download_as_bytes()
        yield RawItem(
            source_uri=f"gs://{bucket_name}/{name}",
            original_filename=Path(name).name,
            data=data,
            source_hash=_hash_bytes(data),
            source_metadata=_drop_empty({
                "vendor": "gcs",
                "bucket": bucket_name,
                "name": name,
                "etag": getattr(blob, "etag", None),
                "size": getattr(blob, "size", None),
                "updated": _iso(getattr(blob, "updated", None)),
            }),
        )


async def _bytes_azure_datalake(
    ds: DataSource, connector: DataConnector, cc: dict,
) -> AsyncIterator[RawItem]:
    from azure.storage.blob import BlobServiceClient

    ds_cfg = _cfg(ds)
    account = str(cc.get("account_name") or "")
    account_key = cc.get("account_key")
    filesystem = str(ds_cfg.get("filesystem") or "")
    prefix = str(ds_cfg.get("path_prefix") or "")
    recursive = bool(ds_cfg.get("recursive", True))
    include = _as_list(ds_cfg.get("include_file_types"))
    exclude = _as_list(ds_cfg.get("exclude_file_types"))

    service = BlobServiceClient(
        account_url=f"https://{account}.blob.core.windows.net",
        credential=account_key,
    )
    container = service.get_container_client(filesystem)
    name_starts = prefix if (not prefix or prefix.endswith("/")) else f"{prefix}/"
    blob_iter = (
        container.list_blobs(name_starts_with=name_starts or None)
        if recursive
        else container.walk_blobs(name_starts_with=name_starts or None, delimiter="/")
    )
    for b in blob_iter:
        name = getattr(b, "name", "") or ""
        if not name or name.endswith("/") or not _filter_ext(name, include, exclude):
            continue
        blob_client = container.get_blob_client(name)
        data = blob_client.download_blob().readall()
        yield RawItem(
            source_uri=f"abfss://{filesystem}@{account}.dfs.core.windows.net/{name}",
            original_filename=Path(name).name,
            data=data,
            source_hash=_hash_bytes(data),
            source_metadata=_drop_empty({
                "vendor": "azure_datalake",
                "account": account,
                "filesystem": filesystem,
                "name": name,
            }),
        )


async def _bytes_web(
    ds: DataSource, connector: DataConnector, cc: dict,
) -> AsyncIterator[RawItem]:
    import httpx

    ds_cfg = _cfg(ds)
    urls = _as_list(ds_cfg.get("urls"))
    if not urls:
        return

    # Same connector-level HTTP auth as the crawler (bearer wins over Basic).
    headers: dict[str, str] = {}
    auth = None
    if cc.get("bearer_token"):
        headers["authorization"] = f"Bearer {cc['bearer_token']}"
    elif cc.get("username") or cc.get("password"):
        auth = httpx.BasicAuth(str(cc.get("username") or ""), str(cc.get("password") or ""))

    async with httpx.AsyncClient(
        follow_redirects=True, timeout=30.0, headers=headers, auth=auth,
    ) as http:
        for url in urls:
            try:
                response = await http.get(url)
                response.raise_for_status()
            except Exception as exc:  # noqa: BLE001
                logger.log(f"bytes/web: request failed for {url}: {exc}")
                continue
            body = response.content
            yield RawItem(
                source_uri=url,
                original_filename=url.rsplit("/", 1)[-1] or url,
                data=body,
                source_hash=_hash_bytes(body),
                source_metadata=_drop_empty({
                    "vendor": "web",
                    "url": url,
                    "status_code": response.status_code,
                    "content_type": response.headers.get("content-type"),
                    "content_length": len(body),
                    "final_url": str(response.url),
                }),
            )


_FETCHERS: dict[str, Fetcher] = {
    "local_filesystem": _fetch_local,
    "s3": _fetch_s3,
    "gcs": _fetch_gcs,
    "azure_datalake": _fetch_azure_datalake,
    "confluence": _fetch_confluence,
    "web": _fetch_web,
}

_BYTES_FETCHERS: dict[str, BytesFetcher] = {
    "local_filesystem": _bytes_local,
    "s3": _bytes_s3,
    "gcs": _bytes_gcs,
    "azure_datalake": _bytes_azure_datalake,
    "web": _bytes_web,
    # Confluence is intentionally not registered — it returns HTML pages,
    # not file bytes, so the tabular pipeline can't consume it.
}

# Public aliases consumed by the graph pipeline. Keep the originals so
# the RAG ingestion loop below keeps working unchanged.
FETCHERS = _FETCHERS
BYTES_FETCHERS = _BYTES_FETCHERS
resolve_embedder = _resolve_embedder
