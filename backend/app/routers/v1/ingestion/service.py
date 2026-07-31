import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ....orm.models.data import DataSource
from ....orm.models.documents import Document, IngestionLog


async def list_documents(
    db: AsyncSession,
    data_source_id: uuid.UUID | None = None,
    collection_id: uuid.UUID | None = None,
) -> list[Document]:
    stmt = select(Document)
    if data_source_id is not None:
        stmt = stmt.where(Document.source_uri.ilike(f"%{data_source_id}%"))
    if collection_id is not None:
        stmt = stmt.where(Document.collection == collection_id)
    rows = (await db.execute(stmt.order_by(Document.ingested_at.desc()))).scalars().all()
    return list(rows)


async def list_ingestion_logs(
    db: AsyncSession,
    document_id: uuid.UUID,
) -> list[IngestionLog]:
    rows = (await db.execute(
        select(IngestionLog)
        .where(IngestionLog.document_id == document_id)
        .order_by(IngestionLog.created_at.asc())
    )).scalars().all()
    return list(rows)


async def get_data_source_or_404(
    db: AsyncSession, data_source_id: uuid.UUID,
) -> DataSource:
    row = (await db.execute(
        select(DataSource).where(DataSource.id == data_source_id)
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Data source not found")
    return row
