"""Функции, которые работают только на Mac (macOS).

Что здесь есть:
- шаг 2: встроенный голос Mac (через стандартную программу macOS «say»).
- шаг 3: где лежат папки Документы, Рабочий стол, Загрузки, Изображения
  (в том числе в iCloud Drive), открытие файла обычной программой;

Что появится по шагам:
- шаг 4: автозапуск при включении компьютера, защита от второго запуска.

Важно: особые библиотеки Mac подключаем внутри функций, а не в начале файла,
чтобы этот файл можно было загрузить и проверить на любой системе.
"""

import logging
import re
import subprocess

zhurnal = logging.getLogger(__name__)

NAZVANIE = "macOS"
# Как назвать компьютер для GigaChat, чтобы советы были именно для него
KOMPYUTER = "компьютер Mac"

PROGRAMMA_SAY = "/usr/bin/say"  # встроенная в macOS «говорилка»
OBYCHNAYA_SKOROST = 175          # слов в минуту при скорости 1.0
GOLOS_PO_UMOLCHANIYU = "Milena"  # русский голос, который есть в macOS


def razobrat_spisok_golosov(vyvod: str) -> list[tuple[str, str]]:
    """Разбирает список голосов от «say -v ?» в пары (название, язык).

    Строка выглядит так: «Milena              ru_RU    # Здравствуйте! Меня зовут Милена.»
    """
    golosa = []
    for stroka in vyvod.splitlines():
        sovpadenie = re.match(r"^(.+?)\s+([a-z]{2,3}[_-][A-Za-z]{2,4})\s+#", stroka)
        if sovpadenie:
            golosa.append((sovpadenie.group(1).strip(), sovpadenie.group(2)))
    return golosa


def vybrat_golos(golosa: list[tuple[str, str]], nazvanie: str = "") -> str | None:
    """Выбирает русский голос: сначала из настроек, потом Milena, потом любой русский."""
    russkie = [imya for imya, yazyk in golosa if yazyk.lower().replace("-", "_").startswith("ru_")]
    if not russkie:
        return None
    for zhelaemyj in (nazvanie, GOLOS_PO_UMOLCHANIYU):
        if zhelaemyj:
            for imya in russkie:
                if imya.lower() == zhelaemyj.lower():
                    return imya
    return russkie[0]


def komanda(golos: str, skorost: float) -> list[str]:
    """Команда для произнесения. Текст передаём не в команде, а отдельно (через ввод),
    поэтому никакой текст не может превратиться в команду."""
    slov_v_minutu = max(80, min(400, round(OBYCHNAYA_SKOROST * skorost)))
    return [PROGRAMMA_SAY, "-v", golos, "-r", str(slov_v_minutu), "-f", "-"]


class NetRusskogoGolosa(Exception):
    """В системе нет ни одного русского голоса."""


class GolosMac:
    """Говорит встроенным русским голосом Mac."""

    def __init__(self, skorost: float, nazvanie: str = ""):
        spisok = subprocess.run(
            [PROGRAMMA_SAY, "-v", "?"], capture_output=True, text=True, timeout=20
        ).stdout
        golos = vybrat_golos(razobrat_spisok_golosov(spisok), nazvanie)
        if golos is None:
            raise NetRusskogoGolosa()
        self.imya = golos
        self.komanda = komanda(golos, skorost)
        zhurnal.info("Голос Mac: %s", golos)

    def skazat(self, tekst: str) -> None:
        """Произносит текст и ждёт, пока договорит."""
        subprocess.run(self.komanda, input=tekst, text=True, timeout=300)


def sozdat_golos(skorost: float, nazvanie: str = ""):
    return GolosMac(skorost, nazvanie)


# Что сказать человеку, если русского голоса нет
KAK_DOBAVIT_GOLOS = (
    "Не нашёл русский голос. Попросите родных добавить его: "
    "Системные настройки → Универсальный доступ → Устный контент → Системный голос → Управление голосами → Русский."
)


# ---------------- Шаг 3: папки пользователя и открытие файлов ----------------

def papki_polzovatelya() -> dict:
    """Где лежат Документы, Рабочий стол, Загрузки и Изображения на Mac.

    Если включено «Рабочий стол и Документы в iCloud», macOS оставляет эти пути прежними.
    """
    from pathlib import Path

    doma = Path.home()
    return {
        "documents": doma / "Documents",
        "desktop": doma / "Desktop",
        "downloads": doma / "Downloads",
        "pictures": doma / "Pictures",
    }


PROGRAMMA_OPEN = "/usr/bin/open"  # встроенная в macOS команда «открыть, как двойным щелчком»


def otkryt_fajl(put) -> None:
    """Открывает файл или папку программой, назначенной в macOS (Pages/Word, Просмотр, Finder)."""
    # «--» значит: дальше только имя файла, а не настройки команды
    subprocess.run([PROGRAMMA_OPEN, "--", str(put)], check=True, timeout=15)


def otkryt_sajt(adres: str) -> None:
    """Открывает адрес в браузере, который выбран в macOS."""
    import webbrowser

    webbrowser.open(adres)
