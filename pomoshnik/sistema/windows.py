"""Функции, которые работают только на Windows (Windows 10 и новее).

Что здесь есть:
- шаг 2: встроенный голос Windows (через SAPI — стандартную «говорилку» Windows).

Что появится по шагам:
- шаг 3: где лежат папки Документы, Рабочий стол, Загрузки, Изображения
  (в том числе перенесённые в OneDrive), открытие файла обычной программой;
- шаг 4: автозапуск при включении компьютера, защита от второго запуска.

Важно: особые библиотеки Windows подключаем внутри функций, а не в начале файла,
чтобы этот файл можно было загрузить и проверить на любой системе.
"""

import logging

zhurnal = logging.getLogger(__name__)

NAZVANIE = "Windows"
# Как назвать компьютер для GigaChat, чтобы советы были именно для него
KOMPYUTER = "компьютер с Windows"

# Код русского языка в Windows (шестнадцатеричный): 419
KOD_RUSSKOGO = "419"


def skorost_v_sapi(skorost: float) -> int:
    """Переводит скорость из настроек (1.0 — обычная) в шкалу Windows от -10 до 10."""
    return max(-10, min(10, round((skorost - 1.0) * 10)))


def vybrat_golos(golosa: list[tuple[str, str]], nazvanie: str = "") -> int | None:
    """Выбирает русский голос из списка (название, коды языков). Возвращает номер или None.

    Если в настройках указано название, сначала ищем русский голос с ним.
    """
    russkie = [
        nomer for nomer, (imya, yazyki) in enumerate(golosa)
        if KOD_RUSSKOGO in [k.strip().lower() for k in yazyki.split(";")]
    ]
    if not russkie:
        return None
    if nazvanie:
        for nomer in russkie:
            if nazvanie.lower() in golosa[nomer][0].lower():
                return nomer
    return russkie[0]


class GolosWindows:
    """Говорит встроенным русским голосом Windows."""

    def __init__(self, skorost: float, nazvanie: str = ""):
        import comtypes
        import comtypes.client

        # Голос создаётся в том же потоке, где будет говорить: так требует Windows
        comtypes.CoInitialize()
        self.sapi = comtypes.client.CreateObject("SAPI.SpVoice")
        tokeny = self.sapi.GetVoices()
        golosa = []
        for i in range(tokeny.Count):
            t = tokeny.Item(i)
            golosa.append((t.GetDescription(), t.GetAttribute("Language") or ""))
        nomer = vybrat_golos(golosa, nazvanie)
        if nomer is None:
            raise NetRusskogoGolosa()
        self.sapi.Voice = tokeny.Item(nomer)
        self.sapi.Rate = skorost_v_sapi(skorost)
        self.imya = golosa[nomer][0]
        zhurnal.info("Голос Windows: %s", self.imya)

    def skazat(self, tekst: str) -> None:
        """Произносит текст и ждёт, пока договорит."""
        self.sapi.Speak(tekst)


class NetRusskogoGolosa(Exception):
    """В системе нет ни одного русского голоса."""


def sozdat_golos(skorost: float, nazvanie: str = ""):
    return GolosWindows(skorost, nazvanie)


# Что сказать человеку, если русского голоса нет
KAK_DOBAVIT_GOLOS = (
    "Не нашёл русский голос. Попросите родных добавить его: "
    "Пуск → Параметры → Время и язык → Речь → Добавить голоса → Русский."
)
