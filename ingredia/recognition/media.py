"""Подготовка изображений с ограничением размера и удалением метаданных."""

import warnings
from collections.abc import Buffer
from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from ingredia.recognition.errors import FailureCode, RecognitionFailure

MAX_INPUT_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 20_000_000


@dataclass(frozen=True)
class PreparedPhoto:
    """Проверенное изображение, перекодированное в JPEG без исходных метаданных."""

    data: bytes = field(repr=False)
    media_type: str = "image/jpeg"


def prepare_photo(data: bytes) -> PreparedPhoto:
    """Проверить и перекодировать изображение в памяти.

    Args:
        data: Байты JPEG или PNG размером не более 5 МиБ.

    Returns:
        Нормализованный JPEG со сторонами не более 2048 пикселей.

    Raises:
        RecognitionFailure: Неподдерживаемый формат, повреждённые данные или превышение лимита.
    """
    if not data or len(data) > MAX_INPUT_BYTES:
        raise RecognitionFailure(FailureCode.INVALID_IMAGE)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.format not in {"JPEG", "PNG"} or image.width * image.height > MAX_PIXELS:
                    raise RecognitionFailure(FailureCode.INVALID_IMAGE)
                image.load()
                normalized = ImageOps.exif_transpose(image).convert("RGB")
                normalized.thumbnail((2048, 2048))
                clean = Image.new("RGB", normalized.size)
                clean.paste(normalized)
                destination = BytesIO()
                clean.save(destination, format="JPEG", quality=88)
                result = destination.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise RecognitionFailure(FailureCode.INVALID_IMAGE) from None
    if len(result) > MAX_INPUT_BYTES:
        raise RecognitionFailure(FailureCode.INVALID_IMAGE)
    return PreparedPhoto(result)


class BoundedPhotoBuffer(BytesIO):
    """Буфер загрузки изображения с ограничением размера."""

    def write(self, data: Buffer, /) -> int:
        """Добавить часть изображения, если она помещается в буфер.

        Args:
            data: Очередной блок двоичных данных.

        Returns:
            Количество записанных байтов.

        Raises:
            RecognitionFailure: Запись превысила бы лимит изображения.
        """
        if self.tell() + memoryview(data).nbytes > MAX_INPUT_BYTES:
            raise RecognitionFailure(FailureCode.INVALID_IMAGE)
        return super().write(data)
