"""Транзакционные обращения с проверкой владельца, администратора и повторной доставки."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ingredia.accounts.access import active_account, active_administrator
from ingredia.accounts.models import AccessDenied
from ingredia.feedback.models import (
    FeedbackExpired,
    FeedbackInput,
    FeedbackPage,
    FeedbackRateLimited,
    FeedbackUnavailable,
    FeedbackView,
)
from ingredia.logging_config import get_logger
from ingredia.storage.models import Account, FeedbackMessage, FeedbackSession


def _view(row: FeedbackMessage, author: Account) -> FeedbackView:
    """Собрать карточку без ORM-состояния и приватных запасов автора.

    Args:
        row: Сохранённое обращение.
        author: Автор обращения, загруженный в той же транзакции.

    Returns:
        Текст обращения, дата и общедоступные сведения об авторе.
    """
    return FeedbackView(
        id=row.id,
        author_name=author.name,
        author_telegram_id=author.telegram_id,
        text=row.text,
        created_at=row.created_at,
    )


class FeedbackService:
    """Хранить обращения и режим их ввода отдельно от распознавания покупок."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], admins: frozenset[int]) -> None:
        """Сохранить хранилище и доверенный список администраторов.

        Args:
            sessions: Фабрика транзакционных сессий.
            admins: Доверенные числовые идентификаторы; пустой набор запрещает чтение inbox.
        """
        self._sessions = sessions
        self._admins = admins

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncSession]:
        """Откатить ошибку хранилища и вернуть вызывающему коду понятный тип отказа.

        Yields:
            Сессия, которая фиксируется только после успешного завершения операции.

        Raises:
            FeedbackUnavailable: Хранилище отклонило выполнение либо фиксацию транзакции.
        """
        try:
            async with self._sessions.begin() as session:
                yield session
        except SQLAlchemyError as error:
            get_logger(__name__).warning("Feedback storage failed: %s", type(error).__name__)
            raise FeedbackUnavailable from error

    async def begin(self, actor: int) -> None:
        """Включить режим обратной связи на пятнадцать минут.

        Args:
            actor: Проверенный идентификатор отправителя.

        Raises:
            AccessDenied: Аккаунт отсутствует или заблокирован.
            FeedbackUnavailable: Хранилище временно недоступно.
        """
        async with self._transaction() as session:
            owner = await active_account(session, actor)
            pending = await session.get(FeedbackSession, owner.id)
            deadline = datetime.now(UTC) + timedelta(minutes=15)
            if pending is None:
                session.add(FeedbackSession(owner_id=owner.id, expires_at=deadline))
                return
            pending.expires_at = deadline

    async def cancel(self, actor: int) -> None:
        """Завершить ввод без сохранения обращения.

        Args:
            actor: Проверенный идентификатор владельца режима.

        Raises:
            AccessDenied: Аккаунт отсутствует или заблокирован.
            FeedbackUnavailable: Хранилище временно недоступно.
        """
        async with self._transaction() as session:
            owner = await active_account(session, actor)
            pending = await session.get(FeedbackSession, owner.id)
            if pending is not None:
                await session.delete(pending)

    async def accepts(self, actor: int, event_key: str) -> bool:
        """Отличить ввод обращения и повтор его доставки от обычного сообщения.

        Args:
            actor: Проверенный идентификатор отправителя.
            event_key: Идентичность сообщения, сформированная адаптером.

        Returns:
            True для открытого режима, включая истёкший, либо уже сохранённого обращения.

        Raises:
            AccessDenied: Аккаунт отсутствует или заблокирован.
            FeedbackUnavailable: Хранилище временно недоступно.
        """
        async with self._transaction() as session:
            owner = await active_account(session, actor)
            if await session.get(FeedbackSession, owner.id) is not None:
                return True
            return (
                await session.scalar(
                    select(FeedbackMessage.id).where(
                        FeedbackMessage.event_key == f"{owner.id}:{event_key}"
                    )
                )
                is not None
            )

    async def send(self, actor: int, event_key: str, content: FeedbackInput) -> FeedbackView:
        """Один раз сохранить обращение и завершить режим ввода.

        Args:
            actor: Проверенный идентификатор отправителя.
            event_key: Непустой ключ доставки длиной до 60 символов без пользовательского текста.
            content: Проверенный текст обращения.

        Returns:
            Сохранённое обращение; при повторе возвращается исходная запись.

        Raises:
            AccessDenied: Аккаунт отсутствует или заблокирован.
            FeedbackUnavailable: Хранилище временно недоступно.
            FeedbackExpired: Режим не открыт либо прошло пятнадцать минут.
            FeedbackRateLimited: С предыдущего нового обращения прошло менее минуты.
            ValueError: Ключ доставки пуст или превышает ограничение.
        """
        if not event_key or len(event_key) > 60:
            raise ValueError("Некорректный ключ доставки")
        async with self._transaction() as session:
            owner = await active_account(session, actor)
            key = f"{owner.id}:{event_key}"
            existing = await session.scalar(
                select(FeedbackMessage).where(FeedbackMessage.event_key == key)
            )
            if existing is not None:
                return _view(existing, owner)
            now = datetime.now(UTC)
            pending = await session.scalar(
                select(FeedbackSession).where(
                    FeedbackSession.owner_id == owner.id, FeedbackSession.expires_at > now
                )
            )
            if pending is None:
                raise FeedbackExpired
            recent = await session.scalar(
                select(FeedbackMessage.id)
                .where(
                    FeedbackMessage.owner_id == owner.id,
                    FeedbackMessage.created_at > now - timedelta(minutes=1),
                )
                .limit(1)
            )
            if recent is not None:
                raise FeedbackRateLimited
            row = FeedbackMessage(owner_id=owner.id, event_key=key, text=content.text)
            session.add(row)
            await session.delete(pending)
            await session.flush()
            return _view(row, owner)

    async def inbox(self, actor: int, page: int = 0) -> FeedbackPage:
        """Выдать администратору не более шести последних обращений.

        Args:
            actor: Проверенный идентификатор администратора.
            page: Номер страницы от нуля до 100000; лишняя страница заменяется последней.

        Returns:
            Обращения от новых к старым, точное количество и фактический номер страницы.

        Raises:
            AccessDenied: Нет текущего административного права.
            FeedbackUnavailable: Хранилище временно недоступно.
            ValueError: Номер страницы вне допустимого диапазона.
        """
        if not 0 <= page <= 100000:
            raise ValueError("Некорректная страница обращений")
        async with self._transaction() as session:
            await active_administrator(session, actor, self._admins)
            total = await session.scalar(select(func.count()).select_from(FeedbackMessage)) or 0
            page = min(page, max(0, (total - 1) // 6))
            rows = await session.execute(
                select(FeedbackMessage, Account)
                .join(Account, Account.id == FeedbackMessage.owner_id)
                .order_by(FeedbackMessage.created_at.desc(), FeedbackMessage.id.desc())
                .offset(page * 6)
                .limit(6)
            )
            return FeedbackPage(
                items=[_view(row, author) for row, author in rows], total=total, page=page
            )

    async def detail(self, actor: int, identifier: str) -> FeedbackView:
        """Открыть текст обращения только после повторной проверки администратора.

        Args:
            actor: Проверенный идентификатор администратора.
            identifier: UUID обращения из недоверенных входных данных.

        Returns:
            Полная карточка обращения с автором и датой.

        Raises:
            AccessDenied: Нет административного права, UUID некорректен или запись отсутствует.
            FeedbackUnavailable: Хранилище временно недоступно.
        """
        try:
            identifier = str(UUID(identifier))
        except ValueError as error:
            raise AccessDenied from error
        async with self._transaction() as session:
            await active_administrator(session, actor, self._admins)
            result = await session.execute(
                select(FeedbackMessage, Account)
                .join(Account, Account.id == FeedbackMessage.owner_id)
                .where(FeedbackMessage.id == identifier)
            )
            found = result.one_or_none()
            if found is None:
                raise AccessDenied
            return _view(found[0], found[1])
