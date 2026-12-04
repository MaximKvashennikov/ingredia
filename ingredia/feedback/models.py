"""Проверенные тексты обращений и независимые от Telegram представления."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FeedbackUnavailable(Exception):
    """Хранилище обращений временно недоступно; операция не подтверждается."""


class FeedbackExpired(Exception):
    """Режим отправки обращения отсутствует или истёк."""


class FeedbackRateLimited(Exception):
    """Новое обращение поступило раньше допустимого интервала."""


class FeedbackInput(BaseModel):
    """Текст обращения с ограничением длины для безопасной выдачи в Telegram."""

    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=3000)

    @field_validator("text")
    @classmethod
    def bounded_text(cls, value: str) -> str:
        """Оставить место для заголовка карточки при подсчёте UTF-16.

        Args:
            value: Непустой текст после удаления внешних пробелов.

        Returns:
            Текст длиной не более 3000 кодовых единиц UTF-16.

        Raises:
            ValueError: Текст превышает лимит, включая дополнительные единицы для эмодзи.
        """
        if len(value.encode("utf-16-le")) // 2 > 3000:
            raise ValueError("Обращение слишком длинное")
        return value


class FeedbackView(BaseModel):
    """Обращение и минимальные сведения об авторе для администратора."""

    id: str
    author_name: str
    author_telegram_id: int
    text: str
    created_at: datetime


class FeedbackPage(BaseModel):
    """Страница из не более шести обращений с точным общим количеством."""

    items: list[FeedbackView]
    total: int
    page: int
