"""Owner preferences the app can change, stored in the `settings` table: key -> JSON.

Each feature keeps its preferences under its own key as a pydantic model with defaults, so
a missing row reads as the defaults.
"""

from typing import Any

from pydantic import BaseModel
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AppSetting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)


async def load_setting[M: BaseModel](session: AsyncSession, key: str, model: type[M]) -> M:
    """The stored value under `key`, or the model's defaults when there is none."""
    row = await session.get(AppSetting, key)
    return model() if row is None else model.model_validate(row.value)


async def save_setting(session: AsyncSession, key: str, value: BaseModel) -> None:
    data = value.model_dump(mode="json")
    await session.execute(
        insert(AppSetting)
        .values(key=key, value=data)
        .on_conflict_do_update(index_elements=[AppSetting.key], set_={"value": data})
    )
