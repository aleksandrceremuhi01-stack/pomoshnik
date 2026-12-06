"""В каком городе живёт человек — чтобы говорить погоду без вопросов.

Сначала город угадываем по часовому поясу компьютера (без интернета и без слежки по IP).
Человек может поправить голосом: «Добрыня, я живу в Бердске».
Город — личные данные (152-ФЗ): он хранится только на этом компьютере (config/gorod.json,
не попадает в git) и не пишется в журнал.
"""

import json
import logging
from pathlib import Path

zhurnal = logging.getLogger(__name__)

# Часовой пояс компьютера → главный город этого пояса (как статья в Википедии)
GORODA_POYASOV = {
    "Europe/Kaliningrad": "Калининград", "Europe/Moscow": "Москва", "Europe/Simferopol": "Симферополь",
    "Europe/Volgograd": "Волгоград", "Europe/Kirov": "Киров", "Europe/Astrakhan": "Астрахань",
    "Europe/Saratov": "Саратов", "Europe/Ulyanovsk": "Ульяновск", "Europe/Samara": "Самара",
    "Asia/Yekaterinburg": "Екатеринбург", "Asia/Omsk": "Омск", "Asia/Novosibirsk": "Новосибирск",
    "Asia/Barnaul": "Барнаул", "Asia/Tomsk": "Томск", "Asia/Novokuznetsk": "Новокузнецк",
    "Asia/Krasnoyarsk": "Красноярск", "Asia/Irkutsk": "Иркутск", "Asia/Chita": "Чита",
    "Asia/Yakutsk": "Якутск", "Asia/Khandyga": "Хандыга", "Asia/Vladivostok": "Владивосток",
    "Asia/Ust-Nera": "Усть-Нера", "Asia/Magadan": "Магадан", "Asia/Sakhalin": "Южно-Сахалинск",
    "Asia/Srednekolymsk": "Среднеколымск", "Asia/Kamchatka": "Петропавловск-Камчатский",
    "Asia/Anadyr": "Анадырь", "Europe/Minsk": "Минск",
}


def chasovoj_poyas() -> str:
    """Название часового пояса компьютера, например «Asia/Novosibirsk». Пусто, если не вышло."""
    try:
        import tzlocal

        return tzlocal.get_localzone_name() or ""
    except Exception as oshibka:
        zhurnal.warning("Не удалось узнать часовой пояс: %s", type(oshibka).__name__)
        return ""


class Gorod:
    """Помнит город человека. vikipediya — откуда брать координаты города."""

    def __init__(self, fajl: Path, vikipediya, poyas=chasovoj_poyas):
        self.fajl = Path(fajl)
        self.vikipediya = vikipediya
        self.poyas = poyas
        self._drugie = {}  # координаты других городов, о которых спрашивали (только в памяти)

    def _prochitat(self) -> dict | None:
        try:
            dannye = json.loads(self.fajl.read_text(encoding="utf-8"))
            if isinstance(dannye.get("gorod"), str) and isinstance(dannye.get("lat"), (int, float)) \
                    and isinstance(dannye.get("lon"), (int, float)):
                return dannye
        except (OSError, ValueError, AttributeError):
            pass
        return None

    def _zapisat(self, dannye: dict) -> None:
        try:
            self.fajl.parent.mkdir(parents=True, exist_ok=True)
            self.fajl.write_text(json.dumps(dannye, ensure_ascii=False), encoding="utf-8")
        except OSError as oshibka:
            zhurnal.warning("Не удалось сохранить город: %s", type(oshibka).__name__)

    def moj(self) -> dict | None:
        """Город человека: {"gorod", "lat", "lon", "sam"}; sam=True — человек назвал его сам.

        None — город неизвестен (часовой пояс не российский). Может обратиться к Википедии
        (один раз), поэтому может выбросить OshibkaSeti.
        """
        dannye = self._prochitat()
        poyas = self.poyas()
        if dannye and (dannye.get("sam") or dannye.get("poyas") == poyas):
            return dannye
        nazvanie = GORODA_POYASOV.get(poyas)
        if not nazvanie:
            return None
        najden = self.vikipediya.najti_gorod(nazvanie)
        if not najden:
            return None
        dannye = {**najden, "sam": False, "poyas": poyas}
        self._zapisat(dannye)
        return dannye

    def zapomnit(self, nazvanie: str) -> dict | None:
        """Человек назвал свой город. None — такого города не нашлось."""
        najden = self.vikipediya.najti_gorod(nazvanie)
        if not najden:
            return None
        dannye = {**najden, "sam": True}
        self._zapisat(dannye)
        zhurnal.info("Город человека сохранён")  # сам город в журнал не пишем
        return dannye

    def nado_podskazat(self, skolko_raz: int = 2) -> bool:
        """Сказать ли подсказку «назовите свой город»: только пока город угадан, и не больше 2 раз."""
        dannye = self._prochitat()
        if not dannye or dannye.get("sam") or dannye.get("podskazok", 0) >= skolko_raz:
            return False
        dannye["podskazok"] = dannye.get("podskazok", 0) + 1
        self._zapisat(dannye)
        return True

    def drugoj(self, nazvanie: str) -> dict | None:
        """Другой город (спросили погоду в Сочи). Не сохраняется на диск."""
        klyuch = nazvanie.strip().lower()
        if klyuch not in self._drugie:
            self._drugie[klyuch] = self.vikipediya.najti_gorod(nazvanie)
        return self._drugie[klyuch]
