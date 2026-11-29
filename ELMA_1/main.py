
import os
import queue
import threading
import tkinter as tk

from pathlib import Path
from tkinter import ttk, filedialog, messagebox

from analyzer import run_analysis


class ProcessAnalyzerApp:

    def __init__(self, root):
        self.root = root

        self.root.title("Анализ бизнес-процессов")
        self.root.geometry("680x430")
        self.root.minsize(580, 380)

        self.input_file = None
        self.output_folder = Path(__file__).resolve().parent / "output"

        self.result_queue = queue.Queue()
        self.analysis_running = False

        self.create_interface()

    def create_interface(self):

        # Основной контейнер.
        main_frame = ttk.Frame(self.root, padding=25)
        main_frame.pack(fill="both", expand=True)

        # Заголовок.
        title = ttk.Label(
            main_frame,
            text="Анализ бизнес-процессов",
            font=("Arial", 18, "bold")
        )
        title.pack(pady=(5, 8))

        description = ttk.Label(
            main_frame,
            text="Выберите журнал событий и запустите анализ."
        )
        description.pack(pady=(0, 25))

        # Выбор файла.
        file_frame = ttk.Frame(main_frame)
        file_frame.pack(fill="x", pady=5)

        self.file_label = ttk.Label(
            file_frame,
            text="Файл не выбран",
            wraplength=430
        )
        self.file_label.pack(
            side="left",
            fill="x",
            expand=True,
            padx=(0, 10)
        )

        self.select_button = ttk.Button(
            file_frame,
            text="Выбрать CSV",
            command=self.select_file
        )
        self.select_button.pack(side="right")

        # Кнопки запуска и открытия результатов.
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(pady=20)

        self.analyze_button = ttk.Button(
            button_frame,
            text="Запустить анализ",
            command=self.start_analysis,
            state="disabled"
        )
        self.analyze_button.pack(
            side="left",
            padx=5,
            ipadx=12,
            ipady=5
        )

        self.open_folder_button = ttk.Button(
            button_frame,
            text="Открыть результаты",
            command=self.open_output_folder,
            state="disabled"
        )
        self.open_folder_button.pack(
            side="left",
            padx=5,
            ipadx=12,
            ipady=5
        )

        # Индикатор выполнения.
        self.progress = ttk.Progressbar(
            main_frame,
            mode="indeterminate",
            length=350
        )

        # Сводка результатов.
        result_frame = ttk.LabelFrame(
            main_frame,
            text="Результаты",
            padding=12
        )
        result_frame.pack(
            fill="both",
            expand=True,
            pady=(5, 15)
        )

        self.result_label = ttk.Label(
            result_frame,
            text="После выполнения анализа здесь появится сводка.",
            justify="left",
            wraplength=560
        )
        self.result_label.pack(
            anchor="w",
            fill="both",
            expand=True
        )

        # Состояние программы.
        self.status_label = ttk.Label(
            main_frame,
            text="Ожидание выбора файла",
            anchor="center"
        )
        self.status_label.pack(fill="x", pady=(5, 0))

    # --------------------------------------------------
    # Выбор CSV-файла
    # --------------------------------------------------

    def select_file(self):

        if self.analysis_running:
            return

        file_path = filedialog.askopenfilename(
            title="Выберите журнал событий",
            filetypes=[
                ("CSV файлы", "*.csv"),
                ("Все файлы", "*.*")
            ]
        )

        if not file_path:
            return

        self.input_file = Path(file_path).resolve()

        self.file_label.config(
            text=f"Выбран файл: {self.input_file.name}"
        )

        self.analyze_button.config(state="normal")
        self.open_folder_button.config(state="disabled")

        self.result_label.config(
            text="Файл выбран. Можно запускать анализ."
        )

        self.status_label.config(
            text="Готово к запуску"
        )

    # --------------------------------------------------
    # Запуск анализа
    # --------------------------------------------------

    def start_analysis(self):

        if self.analysis_running:
            return

        if not self.input_file or not self.input_file.is_file():
            messagebox.showwarning(
                "Внимание",
                "Сначала выберите существующий CSV-файл."
            )
            return

        self.analysis_running = True

        self.select_button.config(state="disabled")
        self.analyze_button.config(state="disabled")
        self.open_folder_button.config(state="disabled")

        self.result_label.config(
            text="Выполняется анализ журнала событий..."
        )

        self.status_label.config(
            text="Выполняется анализ..."
        )

        self.progress.pack(pady=8)
        self.progress.start(10)

        worker = threading.Thread(
            target=self.run_analysis_worker,
            args=(self.input_file, self.output_folder),
            daemon=True
        )

        worker.start()

        self.root.after(100, self.check_analysis_result)

    # --------------------------------------------------
    # Выполнение анализа в отдельном потоке
    # --------------------------------------------------

    def run_analysis_worker(self, input_path, output_path):

        try:
            output_path.mkdir(
                parents=True,
                exist_ok=True
            )

            result = run_analysis(
                str(input_path),
                str(output_path)
            )

            self.result_queue.put({
                "success": True,
                "result": result
            })

        except Exception as error:

            self.result_queue.put({
                "success": False,
                "error": str(error)
            })

    # --------------------------------------------------
    # Получение результатов
    # --------------------------------------------------

    def check_analysis_result(self):

        try:
            result_data = self.result_queue.get_nowait()

        except queue.Empty:

            if self.analysis_running:
                self.root.after(
                    100,
                    self.check_analysis_result
                )

            return

        self.analysis_running = False

        self.progress.stop()
        self.progress.pack_forget()

        self.select_button.config(state="normal")
        self.analyze_button.config(state="normal")

        if not result_data["success"]:

            error = result_data["error"]

            self.status_label.config(
                text="Анализ завершился с ошибкой"
            )

            self.result_label.config(
                text="Не удалось выполнить анализ."
            )

            messagebox.showerror(
                "Ошибка анализа",
                error
            )

            return

        result = result_data["result"]

        summary = (
            "Анализ успешно завершён.\n\n"
            f"Всего событий: {result.get('events', 0)}\n"
            f"Всего процессов: {result.get('processes', 0)}\n"
            f"Структурных отклонений: {result.get('anomalies', 0)}\n"
            f"Процессов с отклонениями: "
            f"{result.get('unique_anomaly_processes', 0)}\n"
            f"Кандидатов по длительности: "
            f"{result.get('duration_candidates', 0)}\n\n"
            "Созданы файлы:\n"
            "• anomalies.csv\n"
            "• analysis.xlsx\n"
        )

        self.result_label.config(text=summary)

        self.status_label.config(
            text="Анализ завершён успешно"
        )

        self.open_folder_button.config(state="normal")

        messagebox.showinfo(
            "Готово",
            "Анализ успешно завершён.\n"
            "Результаты сохранены в папке output."
        )

    # --------------------------------------------------
    # Открытие папки результатов
    # --------------------------------------------------

    def open_output_folder(self):

        if not self.output_folder.exists():
            messagebox.showwarning(
                "Внимание",
                "Папка с результатами ещё не создана."
            )
            return

        try:
            os.startfile(str(self.output_folder))

        except Exception as error:
            messagebox.showerror(
                "Ошибка",
                f"Не удалось открыть папку:\n{error}"
            )


if __name__ == "__main__":

    root = tk.Tk()

    app = ProcessAnalyzerApp(root)

    root.mainloop()
