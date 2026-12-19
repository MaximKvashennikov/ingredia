"""Общие модели сообщений и ответов Chat Completions."""

import base64
from typing import Literal

from pydantic import BaseModel, Field

from ingredia.recognition.media import PreparedPhoto


class TextPart(BaseModel):
    """Текстовая часть мультимодального сообщения."""

    type: Literal["text"] = "text"
    text: str


class ImageURL(BaseModel):
    """Адрес изображения, скрытый в диагностическом представлении модели."""

    url: str = Field(repr=False)

    @classmethod
    def from_photo(cls, photo: PreparedPhoto) -> "ImageURL":
        """Закодировать подготовленное изображение как data URL.

        Args:
            photo: Нормализованные байты и MIME-тип изображения.

        Returns:
            Адрес со встроенными байтами изображения в Base64.
        """
        encoded = base64.b64encode(photo.data).decode("ascii")
        return cls(url=f"data:{photo.media_type};base64,{encoded}")


class ImagePart(BaseModel):
    """Изображение в мультимодальном сообщении."""

    type: Literal["image_url"] = "image_url"
    image_url: ImageURL


class SystemMessage(BaseModel):
    """Системная инструкция с содержимым, скрытым в диагностике."""

    role: Literal["system"] = "system"
    content: str = Field(repr=False)


class UserMessage(BaseModel):
    """Сообщение пользователя с фотографией и текстом задачи."""

    role: Literal["user"] = "user"
    content: list[TextPart | ImagePart] = Field(repr=False)


class PurchaseTextMessage(BaseModel):
    """Список покупок пользователя длиной не более 4000 символов."""

    role: Literal["user"] = "user"
    content: str = Field(max_length=4000, repr=False)


class CompletionMessage(BaseModel):
    """Ответ модели, скрытый в диагностическом представлении."""

    content: str = Field(max_length=50_000, repr=False)


class CompletionChoice(BaseModel):
    """Вариант ответа модели с причиной завершения."""

    message: CompletionMessage
    finish_reason: str


class VisionCompletion(BaseModel):
    """Один ответ модели целиком, до проверки прикладной схемы."""

    choices: list[CompletionChoice] = Field(min_length=1, max_length=1, repr=False)


class RecipeInputMessage(BaseModel):
    """Контекст запасов для рецептов длиной не более 24 000 символов."""

    role: Literal["user"] = "user"
    content: str = Field(max_length=24000, repr=False)
