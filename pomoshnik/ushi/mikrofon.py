"""Микрофон: проверить, что он есть, и получать с него звук кусочками.

Используем библиотеку sounddevice (лицензия MIT). Она работает и на Windows, и на Mac.
Звук никуда не сохраняется: кусочки сразу уходят в распознаватель и забываются.
"""

import logging
import queue

zhurnal = logging.getLogger(__name__)

DLINA_KUSKA_SEK = 0.1  # звук приходит кусочками по 0,1 секунды


class NetMikrofona(Exception):
    """Микрофон не найден или не открывается."""


def _biblioteka():
    """Подключает библиотеку для работы со звуком. Отдельная функция, чтобы её можно было
    подменить в автоматических проверках."""
    import sounddevice

    return sounddevice


def est_li_mikrofon() -> bool:
    """Есть ли в компьютере хоть один микрофон."""
    try:
        _biblioteka().query_devices(kind="input")
        return True
    except Exception:  # любая ошибка здесь значит одно: микрофона нет
        zhurnal.warning("Микрофон не найден")
        return False


class Mikrofon:
    """Открывает микрофон и отдаёт звук кусочками через очередь.

    Использование:
        with Mikrofon(16000) as m:
            kusok = m.sleduyushchij()
    """

    def __init__(self, chastota: int):
        self.chastota = chastota
        self.ochered: queue.Queue = queue.Queue()
        self.potok = None

    def __enter__(self):
        try:
            sd = _biblioteka()

            def prinyat(dannye, kadry, vremya, status):
                # Вызывается библиотекой много раз в секунду: просто кладём кусочек в очередь
                self.ochered.put(dannye[:, 0].copy())

            self.potok = sd.InputStream(
                samplerate=self.chastota,
                channels=1,
                dtype="float32",
                blocksize=int(self.chastota * DLINA_KUSKA_SEK),
                callback=prinyat,
            )
            self.potok.start()
        except Exception as oshibka:
            zhurnal.error("Не удалось открыть микрофон: %s", type(oshibka).__name__)
            raise NetMikrofona() from oshibka
        return self

    def sleduyushchij(self, zhdat_sek: float = 1.0):
        """Следующий кусочек звука или None, если звука пока нет."""
        try:
            return self.ochered.get(timeout=zhdat_sek)
        except queue.Empty:
            return None

    def ochistit(self) -> None:
        """Выбрасывает весь накопившийся звук (например, голос самого помощника)."""
        try:
            while True:
                self.ochered.get_nowait()
        except queue.Empty:
            pass

    def __exit__(self, *args):
        if self.potok is not None:
            self.potok.stop()
            self.potok.close()
