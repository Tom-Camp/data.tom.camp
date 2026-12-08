import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy import func
from sqlmodel import Field, SQLModel
from sqlmodel.main import SQLModelConfig


class ModelBase(SQLModel):
    model_config = SQLModelConfig(
        arbitrary_types_allowed=True,
    )

    id: uuid.UUID = Field(
        default_factory=uuid.uuid4,
        primary_key=True,
    )

    created_date: datetime = Field(  # type: ignore[call-overload]
        default_factory=lambda: datetime.now(UTC),
        sa_type=sa.DateTime(timezone=True),
        sa_column_kwargs={"server_default": func.now()},
        nullable=False,
    )

    updated_date: datetime = Field(  # type: ignore[call-overload]
        default_factory=lambda: datetime.now(UTC),
        sa_type=sa.DateTime(timezone=True),
        sa_column_kwargs={"server_default": func.now(), "onupdate": func.now()},
        nullable=False,
    )
