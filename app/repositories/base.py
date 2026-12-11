"""Generic abstract SQLAlchemy Repository base class."""

from __future__ import annotations

from abc import ABC
from typing import Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import Base

ModelT = TypeVar("ModelT", bound=Base)


class SQLAlchemyRepository(ABC, Generic[ModelT]):
    """Reusable generic data-access base class for SQLAlchemy ORM entities."""

    model_cls: type[ModelT]

    def __init__(self, db: Session) -> None:
        self._db = db

    @property
    def db(self) -> Session:
        return self._db

    def get_by_id(self, entity_id: int | str) -> ModelT | None:
        return self._db.get(self.model_cls, entity_id)

    def count(self) -> int:
        stmt = select(func.count()).select_from(self.model_cls)
        return int(self._db.execute(stmt).scalar_one())

    def add(self, entity: ModelT, *, commit: bool = True) -> ModelT:
        self._db.add(entity)
        if commit:
            self._db.commit()
            self._db.refresh(entity)
        return entity

    def delete(self, entity: ModelT, *, commit: bool = True) -> None:
        self._db.delete(entity)
        if commit:
            self._db.commit()

    def delete_by_id(self, entity_id: int | str) -> bool:
        entity = self.get_by_id(entity_id)
        if entity is None:
            return False
        self.delete(entity, commit=True)
        return True
