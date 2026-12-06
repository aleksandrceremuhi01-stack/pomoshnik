"""Мозг: всё общение с нейросетью GigaChat — только здесь.

Как устроено:
- «Подключение» знает, КУДА и КАК отправить вопрос (сейчас: прямо в GigaChat по ключу).
  Для продажи появится другое подключение (через сервер-посредник или cloud.ru).
  Меняется оно в одном месте: функция sozdat_podklyuchenie() ниже.
- «Мозг» знает, ЧТО отправить: инструкцию для GigaChat, несколько последних сообщений
  разговора и вопрос человека. И что сказать человеку, если что-то пошло не так.

Главное правило: мозг никогда не роняет программу и не показывает технических ошибок.
"""

import json
import logging
import re
import threading
from dataclasses import dataclass, field

from pomoshnik.spravki import vremya

zhurnal = logging.getLogger(__name__)

# Инструкция для GigaChat из ТЗ (раздел 7). {imya} подставляется из настроек.
INSTRUKCIYA = (
    "Ты голосовой помощник по имени {imya} для пожилого человека. Отвечай по-русски, на «вы», "
    "вежливо и тепло. Говори коротко: одно–три простых предложения, без терминов. Твой ответ "
    "прочитают вслух, поэтому не используй списки, смайлики, ссылки и разметку. Если просьба "
    "непонятна, задай один уточняющий вопрос. Ничего не выдумывай: если не знаешь, так и скажи. "
    "Действия на компьютере выполняй только через функции. Если человек хочет научиться сам, "
    "объясняй по одному шагу и жди, пока он сделает. Никогда не проси и не принимай пароли, коды "
    "из СМС, данные карт и паспорта. Если человек говорит, что ему звонят из банка, полиции или "
    "«службы безопасности» и просят деньги, перевод или код, спокойно предупреди, что это похоже "
    "на мошенников, и посоветуй положить трубку и позвонить родным."
)

# Дополнение к инструкции: на каком компьютере человек (решено с пользователем 6.12.2026),
# иначе GigaChat советует наугад, например несуществующее приложение
O_KOMPYUTERE = " У человека {kompyuter}: советы давай именно для него."

# Дополнение к инструкции (шаг 3): удалять программа не умеет вообще, пусть GigaChat так и говорит,
# а не уточняет, «какие фотографии удалить»
O_DEJSTVIYAH = (" Удалять, перемещать и переименовывать файлы ты не умеешь: если просят, спокойно скажи об этом"
                " и посоветуй попросить родных.")

# Что сказать человеку при разных бедах — спокойно и без технических слов
FRAZY = {
    "net_klyucha": "Я пока не подключён к GigaChat. Попросите родных добавить ключ.",
    "net_svyazi": "Нет связи с интернетом. Попробуйте чуть позже.",
    "klyuch": "Не получается подключиться к GigaChat. Попросите родных проверить ключ.",
    "zanyat": "Я сейчас немного занят. Попробуйте, пожалуйста, через минуту.",
    "zakonchilos": "Закончился запас бесплатных ответов GigaChat. Попросите родных проверить.",
    "oshibka": "Что-то пошло не так. Попробуйте, пожалуйста, ещё раз чуть позже.",
    "pusto": "Простите, я не нашёл, что ответить. Скажите, пожалуйста, по-другому.",
    "mnogo_dejstvij": "Я уже сделал {} действий подряд и остановился. Скажите, что делать дальше.",
}


@dataclass
class OtvetModeli:
    """Что вернула нейросеть: текст или просьбу выполнить действие (функцию)."""

    tekst: str = ""
    funkciya: dict | None = None        # {"name": ..., "arguments": {...}}
    functions_state_id: str | None = None
    tokeny: dict = field(default_factory=dict)


class OshibkaMozga(Exception):
    """Понятная ошибка подключения. vid — ключ из FRAZY."""

    def __init__(self, vid: str):
        super().__init__(vid)
        self.vid = vid


def ochistit_dlya_rechi(tekst: str) -> str:
    """Убирает из ответа то, что нельзя прочитать вслух: разметку, ссылки, смайлики."""
    tekst = re.sub(r"https?://\S+", "", tekst)                      # ссылки
    tekst = re.sub(r"[*_#`>|~]+", "", tekst)                         # разметка
    tekst = re.sub(r"^\s*[-•]\s*", "", tekst, flags=re.MULTILINE)    # маркеры списков
    tekst = re.sub(r"^\s*\d+[.)]\s*", "", tekst, flags=re.MULTILINE)  # нумерация
    # Смайлики и прочие значки (всё за пределами обычных букв, цифр и знаков)
    tekst = "".join(b for b in tekst if ord(b) < 0x2190)
    tekst = re.sub(r"\s+", " ", tekst)
    return tekst.strip()


class Mozg:
    """Задаёт вопросы GigaChat и возвращает ответ, который можно сразу сказать вслух.

    Если подключены «руки», GigaChat может попросить выполнить действие. Тогда мозг
    передаёт просьбу рукам, а результат — обратно GigaChat (как в Cline). Не больше
    maks_dejstvij действий на одну просьбу.
    """

    def __init__(self, podklyuchenie, imya: str, soobshenij_v_istorii: int = 6, kompyuter: str = "",
                 ruki=None, maks_dejstvij: int = 5, spravki=None):
        self.podklyuchenie = podklyuchenie  # None, если ключа нет
        self.instrukciya = INSTRUKCIYA.format(imya=imya)
        if kompyuter:
            self.instrukciya += O_KOMPYUTERE.format(kompyuter=kompyuter)
        if ruki is not None:
            self.instrukciya += O_DEJSTVIYAH
        self.soobshenij_v_istorii = soobshenij_v_istorii
        self.istoriya: list[dict] = []
        self.ruki = ruki
        self.spravki = spravki  # погода, курсы, Википедия (pomoshnik/spravki)
        # Все функции, которые может выбрать GigaChat: действия рук и справки
        self.funkcii = (list(ruki.funkcii) if ruki is not None else []) + \
                       (list(spravki.funkcii) if spravki is not None else [])
        self.maks_dejstvij = maks_dejstvij
        # Бесплатный режим разрешает только один запрос за раз: замок не пускает второй
        self.zamok = threading.Lock()

    def otvetit(self, vopros: str, podtverdit=None, skazat=None) -> str:
        """Возвращает ответ для человека. Никогда не выбрасывает ошибок.

        podtverdit(вопрос) -> bool — спросить у человека «да/нет» (для действий);
        skazat(текст) — сказать вслух сразу (например, прочитать документ).
        """
        with self.zamok:
            # Простые вопросы (время, погода, курс) — сразу, без GigaChat: ноль токенов
            bystryj = self.spravki.bystryj_otvet(vopros) if self.spravki is not None else None
            if bystryj:
                zhurnal.info("Ответ без GigaChat")
                self._zapomnit(vopros, bystryj)
                return bystryj
            if self.podklyuchenie is None:
                return FRAZY["net_klyucha"]
            # Инструкция всегда одинаковая: тогда GigaChat берёт её из кэша и не берёт за неё плату
            soobshcheniya = [{"role": "system", "content": self.instrukciya}]
            if self.soobshenij_v_istorii > 0:
                soobshcheniya += self.istoriya[-self.soobshenij_v_istorii:]
            # Какое сегодня число — в конце, к самому вопросу (около 15 токенов)
            sejchas = vremya.dlya_gigachat() if self.spravki is not None else ""
            soobshcheniya.append({"role": "user", "content": sejchas + vopros})
            funkcii = self._nuzhnye_funkcii(vopros)

            vsego = {"zapros": 0, "otvet": 0, "vsego": 0, "iz_kesha": 0}
            dejstvij = 0
            itog = None
            try:
                while itog is None:
                    otvet = self.podklyuchenie.sprosit(soobshcheniya, funkcii)
                    for k in vsego:
                        vsego[k] += (otvet.tokeny or {}).get(k) or 0

                    if not (otvet.funkciya and self._kto_delaet(otvet.funkciya.get("name", ""))):
                        itog = ochistit_dlya_rechi(otvet.tekst or "") or FRAZY["pusto"]
                        break
                    if dejstvij >= self.maks_dejstvij:
                        itog = FRAZY["mnogo_dejstvij"].format(dejstvij)
                        break
                    dejstvij += 1
                    imya = otvet.funkciya.get("name", "")
                    argumenty = otvet.funkciya.get("arguments") or {}
                    rezultat = self._kto_delaet(imya).vypolnit(imya, argumenty, podtverdit, skazat)
                    if rezultat.get("status") in ("otmeneno", "otkaz") or rezultat.get("zavershit"):
                        # Человек сказал «нет», просьба про пароли/карты или документ уже прочитан:
                        # отвечает сама программа
                        itog = rezultat["skazat"]
                        break
                    soobshcheniya.append({
                        "role": "assistant", "content": "",
                        "function_call": {"name": imya, "arguments": argumenty},
                        "functions_state_id": otvet.functions_state_id,
                    })
                    soobshcheniya.append({
                        "role": "function", "name": imya,
                        "content": json.dumps(rezultat, ensure_ascii=False),
                    })
            except OshibkaMozga as oshibka:
                zhurnal.warning("GigaChat не ответил: %s", oshibka.vid)
                itog = FRAZY.get(oshibka.vid, FRAZY["oshibka"])
            except Exception as oshibka:
                zhurnal.error("Неожиданная ошибка мозга: %s", type(oshibka).__name__)
                itog = FRAZY["oshibka"]

            if vsego["vsego"]:
                # Пригодится, чтобы посчитать, сколько стоит один пользователь в месяц
                zhurnal.info(
                    "Токены GigaChat: запрос %s (из них из кэша %s), ответ %s, всего %s, без кэша %s; действий: %s",
                    vsego["zapros"], vsego["iz_kesha"], vsego["otvet"], vsego["vsego"],
                    vsego["vsego"] - vsego["iz_kesha"], dejstvij,
                )
            if itog in (FRAZY["oshibka"], FRAZY["net_svyazi"], FRAZY["klyuch"], FRAZY["zanyat"], FRAZY["zakonchilos"]):
                return itog  # беду в историю разговора не записываем
            self._zapomnit(vopros, itog)
            return itog

    def _nuzhnye_funkcii(self, vopros: str) -> list | None:
        """Описания функций дорогие (тысячи токенов), поэтому отправляем только нужные:
        действия — если просьба про файлы или сайты, справки — если про погоду, курс, Википедию.
        Смотрим и на прошлый вопрос, чтобы понять продолжение («а завтра?»)."""
        proshlyj = next((s["content"] for s in reversed(self.istoriya) if s["role"] == "user"), "")
        funkcii = []
        for instrument in (self.ruki, self.spravki):
            if instrument is None:
                continue
            nuzhny = getattr(instrument, "nuzhny", None)
            if nuzhny is None or nuzhny(vopros) or (len(vopros.split()) <= 4 and nuzhny(proshlyj)):
                funkcii += list(instrument.funkcii)
        return funkcii or None

    def _kto_delaet(self, imya: str):
        """Кто выполняет функцию: справки или руки. None — такой функции нет."""
        if self.spravki is not None and imya in self.spravki.nazvaniya:
            return self.spravki
        if self.ruki is not None:
            return self.ruki  # неизвестное название руки сами вежливо отклонят
        return None

    def _zapomnit(self, vopros: str, otvet: str) -> None:
        """Запоминает вопрос и ответ, чтобы GigaChat понимал продолжение («а завтра?»)."""
        self.istoriya += [
            {"role": "user", "content": vopros},
            {"role": "assistant", "content": otvet},
        ]
        # Храним не больше, чем нужно отправлять
        self.istoriya = self.istoriya[-self.soobshenij_v_istorii:] if self.soobshenij_v_istorii else []


def sozdat_podklyuchenie(nastrojki, klyuch: str | None):
    """ЕДИНСТВЕННОЕ место, где выбирается способ связи с нейросетью.

    Сейчас: прямо в GigaChat по ключу из config/secrets.toml (бесплатный режим, только для разработки).
    Для продажи сюда добавим подключение через свой сервер (шаг 6).
    """
    if not klyuch:
        return None
    from pomoshnik.mozg.gigachat_pryamo import PodklyuchenieGigaChat

    return PodklyuchenieGigaChat(klyuch, nastrojki.model)
