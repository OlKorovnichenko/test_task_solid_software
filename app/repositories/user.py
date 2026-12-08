from uuid import UUID

from app.models import User
from app.repositories.base import BaseUserRepository, SQLAlchemyRepository


class UserRepository(SQLAlchemyRepository, BaseUserRepository):
    def get(self, user_id: UUID) -> User | None:
        return self._session.get(User, user_id, populate_existing=True)
