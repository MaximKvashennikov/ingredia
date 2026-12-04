"""Shared transactional owner authorization for private application services."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ingredia.accounts.models import AccessDenied
from ingredia.storage.models import Account


async def active_account(session: AsyncSession, telegram_id: int) -> Account:
    """Lock and verify the actor before reading or changing private persistent data."""
    account = await session.scalar(
        select(Account).where(Account.telegram_id == telegram_id).with_for_update()
    )
    if account is None or account.blocked:
        raise AccessDenied
    return account


async def active_administrator(
    session: AsyncSession, actor: int, admins: frozenset[int]
) -> Account:
    """Проверить административное право и заблокировать строку активного аккаунта.

    Args:
        session: Текущая транзакция операции.
        actor: Проверенный числовой идентификатор отправителя.
        admins: Доверенный список; пустой набор запрещает доступ.

    Returns:
        Активный аккаунт администратора под блокировкой до завершения транзакции.

    Raises:
        AccessDenied: Отправитель не администратор, отсутствует или заблокирован.
    """
    if actor not in admins:
        raise AccessDenied
    return await active_account(session, actor)
