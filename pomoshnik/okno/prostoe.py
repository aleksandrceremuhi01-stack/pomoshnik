"""Временное простое окно для шага 1: крупно показывает, что происходит и что услышал помощник.

Настоящее окно с большими кнопками сделаем на шаге 4.
Используем tkinter: он встроен в Python, ничего ставить не нужно.
"""

import queue
import tkinter as tk

FON = "#000000"         # чёрный фон
TEKST = "#FFFFFF"       # белые буквы: самый высокий контраст
VAZHNO = "#FFD400"      # жёлтый для состояния


class ProstoeOkno:
    """Окно с двумя надписями: состояние сверху и услышанный текст ниже."""

    def __init__(self, razmer_shrifta: int, zagolovok: str):
        self.ochered: queue.Queue = queue.Queue()
        self.okno = tk.Tk()
        self.okno.title(zagolovok)
        self.okno.configure(bg=FON)
        self.okno.geometry("1000x600")
        shrift = ("Arial", razmer_shrifta, "bold")
        self.sostoyanie = tk.Label(
            self.okno, text="Готовлюсь…", font=shrift, fg=VAZHNO, bg=FON, wraplength=950
        )
        self.sostoyanie.pack(pady=40, padx=20)
        self.tekst = tk.Label(
            self.okno, text="", font=shrift, fg=TEKST, bg=FON, wraplength=950, justify="center"
        )
        self.tekst.pack(pady=20, padx=20, expand=True)
        # Подстраиваем перенос строк под ширину окна
        self.okno.bind("<Configure>", self._razmer_izmenilsya)

    def _razmer_izmenilsya(self, sobytie):
        shirina = max(300, self.okno.winfo_width() - 50)
        self.sostoyanie.configure(wraplength=shirina)
        self.tekst.configure(wraplength=shirina)

    # Эти два метода можно вызывать из другого потока: они только кладут сообщение в очередь
    def pokazat_sostoyanie(self, tekst: str) -> None:
        self.ochered.put(("sostoyanie", tekst))

    def pokazat_tekst(self, tekst: str) -> None:
        self.ochered.put(("tekst", tekst))

    def _obnovit(self):
        """Каждые 0,1 секунды забираем сообщения из очереди и меняем надписи."""
        try:
            while True:
                chto, tekst = self.ochered.get_nowait()
                if chto == "sostoyanie":
                    self.sostoyanie.configure(text=tekst)
                else:
                    self.tekst.configure(text=tekst)
        except queue.Empty:
            pass
        self.okno.after(100, self._obnovit)

    def zapustit(self) -> None:
        """Показывает окно. Возвращается, когда окно закрыли."""
        self.okno.after(100, self._obnovit)
        self.okno.mainloop()
