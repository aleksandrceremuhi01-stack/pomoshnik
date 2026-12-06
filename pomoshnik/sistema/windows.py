"""Функции, которые работают только на Windows (Windows 10 и новее).

Что здесь есть:
- шаг 2: встроенный голос Windows (через SAPI — стандартную «говорилку» Windows).
- шаг 3: где лежат папки Документы, Рабочий стол, Загрузки, Изображения
  (в том числе перенесённые в OneDrive), открытие файла обычной программой;

Что появится по шагам:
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


# ---------------- Шаг 3: папки пользователя и открытие файлов ----------------

# Постоянные коды папок Windows (Known Folder ID). По ним Windows сама говорит,
# где на самом деле лежит папка, даже если её перенесли в OneDrive или на другой диск.
KODY_PAPOK = {
    "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
}


def _papka_po_kodu(kod: str):
    """Спрашивает у Windows настоящий путь папки по её коду. None, если не получилось."""
    import ctypes
    from ctypes import wintypes
    from pathlib import Path

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    guid = GUID()
    ctypes.oledll.ole32.CLSIDFromString(kod, ctypes.byref(guid))
    put = ctypes.c_wchar_p()
    try:
        ctypes.oledll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(put))
        return Path(put.value) if put.value else None
    except OSError:
        return None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(put)


def papki_polzovatelya() -> dict:
    """Где лежат Документы, Рабочий стол, Загрузки и Изображения на этом компьютере."""
    from pathlib import Path

    papki = {}
    for klyuch, kod in KODY_PAPOK.items():
        put = None
        try:
            put = _papka_po_kodu(kod)
        except Exception as oshibka:
            zhurnal.warning("Windows не назвала папку %s: %s", klyuch, type(oshibka).__name__)
        if put is None:
            # Запасной вариант: обычное место в папке пользователя
            zapas = {"documents": "Documents", "desktop": "Desktop",
                     "downloads": "Downloads", "pictures": "Pictures"}[klyuch]
            put = Path.home() / zapas
        papki[klyuch] = put
    return papki


def otkryt_fajl(put) -> None:
    """Открывает файл или папку той программой, которая назначена в Windows (Word, Фотографии…)."""
    import os

    os.startfile(str(put))  # только открывает, как двойной щелчок мышью


def otkryt_sajt(adres: str) -> None:
    """Открывает адрес в браузере, который выбран в Windows."""
    import webbrowser

    webbrowser.open(adres)
