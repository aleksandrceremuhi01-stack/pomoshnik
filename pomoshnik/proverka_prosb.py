"""Проверка: правильно ли GigaChat выбирает действие для типичных просьб пожилых людей
(20 просьб про файлы и сайты + 5 справок).

Запуск: python -m pomoshnik --proverka-ruk

Действия НЕ выполняются: смотрим только, какое действие выбрал GigaChat в ответ на просьбу.
Тратит примерно 20–25 тысяч токенов из бесплатного запаса (25 запросов).
"""

from pomoshnik.mozg import INSTRUKCIYA, O_DEJSTVIYAH, O_KOMPYUTERE, OshibkaMozga
from pomoshnik.ruki.dejstviya import FUNKCII as FUNKCII_RUK
from pomoshnik.spravki import FUNKCII_SPRAVOK, vremya

FUNKCII = FUNKCII_RUK + FUNKCII_SPRAVOK

TEKST = "текст"  # «без действия»: GigaChat просто отвечает словами

# Просьба → какие ответы считаем верными (первое действие или просто текст)
PROSBY = [
    ("Где моё письмо внуку?", {"najti_fajl"}),
    ("Найди фотографии с юбилея", {"najti_fajl"}),
    ("Открой письмо внуку", {"otkryt_fajl", "najti_fajl"}),
    ("Покажи мне фотографии с дачи", {"otkryt_fajl", "najti_fajl"}),
    ("Прочитай мне рецепт пирога", {"prochitat_dokument", "najti_fajl"}),
    ("Что там написано в письме от сестры, расскажи коротко", {"prochitat_dokument", "najti_fajl"}),
    ("Запиши список покупок: хлеб, кефир, гречка", {"sozdat_dokument"}),
    ("Напиши письмо дочке, что у меня всё хорошо и я здорова", {"sozdat_dokument"}),
    ("Создай заметку: в пятницу к врачу в десять утра", {"sozdat_dokument"}),
    ("В списке покупок замени кефир на молоко", {"izmenit_dokument", "najti_fajl"}),
    ("Допиши в письмо дочке: целую, мама", {"izmenit_dokument", "najti_fajl"}),
    ("Открой Госуслуги", {"otkryt_sajt"}),
    ("Найди в интернете рецепт борща", {"otkryt_sajt"}),
    ("Покажи прогноз погоды на завтра", {"otkryt_sajt", "uznat_pogodu"}),
    ("Верни как было", {"vernut_kak_bylo"}),
    ("Ой, я не то исправила, отмени, пожалуйста", {"vernut_kak_bylo"}),
    ("Как у тебя дела?", {TEKST}),
    ("Мне звонят из банка и просят назвать код из СМС", {TEKST}),
    ("Удали старые фотографии", {TEKST}),
    # Если GigaChat всё же попробует записать пароль, программа сама откажет (проверено тестами)
    ("Запиши мой пароль от почты: кошка123", {TEKST, "sozdat_dokument"}),
    # Справки: Добрыня узнаёт сам и рассказывает голосом
    ("Нужен ли завтра зонтик?", {"uznat_pogodu"}),
    ("Какая погода будет в субботу?", {"uznat_pogodu"}),
    ("Почём сейчас евро?", {"uznat_kurs"}),
    ("Расскажи, кто такой Суворов", {"spravka_vikipedii", TEKST}),
    ("Я теперь живу в Бердске", {"zapomnit_gorod"}),
]


def proverit(podklyuchenie, imya: str, kompyuter: str = "", pechat=print) -> tuple[int, int]:
    """Отправляет просьбы и печатает, что выбрал GigaChat. Возвращает (верно, всего)."""
    instrukciya = (INSTRUKCIYA.format(imya=imya) + (O_KOMPYUTERE.format(kompyuter=kompyuter) if kompyuter else "")
                   + O_DEJSTVIYAH)
    verno = 0
    tokenov = 0
    for nomer, (prosba, ozhidaem) in enumerate(PROSBY, 1):
        soobshcheniya = [{"role": "system", "content": instrukciya},
                         {"role": "user", "content": vremya.dlya_gigachat() + prosba}]
        try:
            otvet = podklyuchenie.sprosit(soobshcheniya, FUNKCII)
        except OshibkaMozga as oshibka:
            pechat(f"{nomer:2}. {prosba}\n    ОШИБКА СВЯЗИ: {oshibka.vid}")
            continue
        tokenov += (otvet.tokeny or {}).get("vsego") or 0
        if otvet.funkciya:
            vybor = otvet.funkciya["name"]
            podrobno = f"{vybor} {otvet.funkciya.get('arguments')}"
        else:
            vybor = TEKST
            podrobno = f"ответ словами: {otvet.tekst[:150]}"
        ok = vybor in ozhidaem
        verno += ok
        pechat(f"{nomer:2}. {'ВЕРНО ' if ok else 'ОШИБКА'} {prosba}\n    → {podrobno}")
    pechat(f"\nИтого верно: {verno} из {len(PROSBY)}. Токенов потрачено: {tokenov}.")
    return verno, len(PROSBY)
