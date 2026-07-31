"""Admin-only routes.

Currently exposes a single dashboard overview endpoint. Auth is gated on
the same role threshold as the workspace admin endpoints (role >= 2).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from .service import admin_dashboard_overview

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/dashboard/overview")
async def get_dashboard_overview(
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await admin_dashboard_overview(db)
