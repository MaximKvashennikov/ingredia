"""Ограничения допуска к распознаванию в пределах процесса."""

from collections import OrderedDict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from ingredia.recognition.errors import FailureCode, RecognitionFailure


class TrialAdmission:
    """Ограничивать параллельность, повторы событий и частоту запросов."""

    def __init__(
        self,
        allowed_user_ids: frozenset[int] | None,
        cooldown_seconds: float,
        clock: Callable[[], float],
    ) -> None:
        """Настроить ограничения попыток распознавания.

        Args:
            allowed_user_ids: Разрешённые ID или None для открытого доступа.
            cooldown_seconds: Минимальный промежуток между попытками пользователя, в секундах.
            clock: Монотонные часы для расчёта промежутков.
        """
        self._allowed = allowed_user_ids
        self._cooldown = cooldown_seconds
        self._clock = clock
        self._last: OrderedDict[int, float] = OrderedDict()
        self._seen: deque[tuple[int, int]] = deque(maxlen=256)
        self._busy = False

    @contextmanager
    def admit(self, user_id: int, message_id: int) -> Iterator[None]:
        """Зарезервировать место для запроса до загрузки изображения.

        Args:
            user_id: Проверенный идентификатор отправителя.
            message_id: Идентификатор входного события для защиты от повторов.

        Yields:
            Управление внутри активного запроса. Место освобождается при выходе.

        Raises:
            RecognitionFailure: Пользователь недопущен, запрос уже был или ресурс занят.
        """
        self._check_access(user_id)
        self._check_request(user_id, message_id)
        self._remember(user_id, message_id)
        self._busy = True
        try:
            yield
        finally:
            self._busy = False

    def _check_access(self, user_id: int) -> None:
        if self._allowed is not None and user_id not in self._allowed:
            raise RecognitionFailure(FailureCode.FORBIDDEN)

    def _check_request(self, user_id: int, message_id: int) -> None:
        if (user_id, message_id) in self._seen:
            raise RecognitionFailure(FailureCode.DUPLICATE)
        if self._busy:
            raise RecognitionFailure(FailureCode.BUSY)
        elapsed = self._clock() - self._last.get(user_id, float("-inf"))
        if elapsed < self._cooldown:
            raise RecognitionFailure(FailureCode.COOLDOWN)

    def _remember(self, user_id: int, message_id: int) -> None:
        self._seen.append((user_id, message_id))
        self._last[user_id] = self._clock()
        self._last.move_to_end(user_id)
        if len(self._last) > 256:
            self._last.popitem(last=False)
