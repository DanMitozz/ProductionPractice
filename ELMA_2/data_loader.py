
from pathlib import Path

import pandas as pd


# Путь к исходному CSV
BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "students.csv"

# Обязательные столбцы журнала
REQUIRED_COLUMNS = [
    "ProcessInstanceId",
    "EventId",
    "EventIndex",
    "ActivityId",
    "ActivityName",
    "EventType",
    "Timestamp",
    "TaskId",
    "UserId",
    "Role",
    "Result",
    "Amount",
    "TemplateVersion"
]


def load_event_log(file_path=DATA_PATH):
    """
    Загружает журнал событий из CSV,
    проверяет структуру и подготавливает данные.
    """

    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(
            f"Файл журнала не найден: {file_path}"
        )

    print("=" * 60)
    print("ЗАГРУЗКА ЖУРНАЛА СОБЫТИЙ")
    print("=" * 60)

    # Читаем CSV с сохранением UUID как текстовых значений
    df = pd.read_csv(
        file_path,
        encoding="utf-8-sig",
        dtype={
            "ProcessInstanceId": "string",
            "EventId": "string",
            "ActivityId": "string",
            "TaskId": "string",
            "UserId": "string"
        }
    )

    print(f"Файл: {file_path.name}")
    print(f"Количество строк: {len(df)}")

    # Проверяем наличие необходимых столбцов
    missing_columns = [
        column
        for column in REQUIRED_COLUMNS
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Отсутствуют обязательные столбцы: {missing_columns}"
        )

    # Оставляем столбцы в установленном порядке
    df = df[REQUIRED_COLUMNS].copy()

    # Проверяем числовые поля
    df["EventIndex"] = pd.to_numeric(
        df["EventIndex"],
        errors="raise"
    ).astype("int64")

    df["Amount"] = pd.to_numeric(
        df["Amount"],
        errors="raise"
    )

    df["TemplateVersion"] = pd.to_numeric(
        df["TemplateVersion"],
        errors="raise"
    ).astype("int64")

    # Преобразуем время событий
    df["Timestamp"] = pd.to_datetime(
        df["Timestamp"],
        format="ISO8601",
        errors="coerce"
    )

    # Проверяем корректность времени
    if df["Timestamp"].isna().any():
        raise ValueError(
            "Обнаружены некорректные значения Timestamp"
        )

    # Проверяем обязательные идентификаторы
    identifiers = [
        "ProcessInstanceId",
        "EventId",
        "ActivityId"
    ]

    for column in identifiers:
        if df[column].isna().any():
            raise ValueError(
                f"Обнаружены пустые значения в {column}"
            )

    # Проверяем уникальность EventId
    duplicate_events = df["EventId"].duplicated().sum()

    if duplicate_events:
        raise ValueError(
            f"Обнаружены повторяющиеся EventId: {duplicate_events}"
        )

    # Проверяем уникальность EventIndex внутри экземпляра
    duplicate_indexes = df.duplicated(
        subset=["ProcessInstanceId", "EventIndex"]
    ).sum()

    if duplicate_indexes:
        raise ValueError(
            "Обнаружены повторяющиеся EventIndex "
            "внутри экземпляров процесса"
        )

    # Сортируем по экземпляру и числовому порядку событий
    df = df.sort_values(
        ["ProcessInstanceId", "EventIndex"]
    ).reset_index(drop=True)

    print("Структура CSV проверена.")
    print("Идентификаторы проверены.")
    print("Временные метки преобразованы.")
    print("События отсортированы.")

    return df


def validate_event_log(df):
    """
    Проверяет логическую целостность историй процессов.
    """

    print("\n" + "=" * 60)
    print("ПРОВЕРКА ЦЕЛОСТНОСТИ ЖУРНАЛА")
    print("=" * 60)

    warnings = []

    grouped = df.groupby("ProcessInstanceId", sort=False)

    # Проверяем последовательность EventIndex
    incorrect_indexes = []

    for process_id, group in grouped:
        indexes = group["EventIndex"].tolist()

        expected = list(range(1, len(group) + 1))

        if indexes != expected:
            incorrect_indexes.append(process_id)

    if incorrect_indexes:
        warnings.append(
            f"Нарушена последовательность EventIndex "
            f"в {len(incorrect_indexes)} экземплярах"
        )

    # Проверяем начальные события
    first_events = grouped.first()

    incorrect_starts = (
        first_events["EventType"] != "process_started"
    ).sum()

    if incorrect_starts:
        warnings.append(
            f"Некорректные начальные события: {incorrect_starts}"
        )

    # Проверяем конечные события
    last_events = grouped.last()

    incorrect_ends = (
        last_events["EventType"] != "process_completed"
    ).sum()

    if incorrect_ends:
        warnings.append(
            f"Некорректные конечные события: {incorrect_ends}"
        )

    # Проверяем наличие граничных событий
    start_counts = (
        df[df["EventType"] == "process_started"]
        .groupby("ProcessInstanceId")
        .size()
    )

    end_counts = (
        df[df["EventType"] == "process_completed"]
        .groupby("ProcessInstanceId")
        .size()
    )

    missing_starts = (start_counts.reindex(
        grouped.groups.keys(), fill_value=0
    ) != 1).sum()

    missing_ends = (end_counts.reindex(
        grouped.groups.keys(), fill_value=0
    ) != 1).sum()

    if missing_starts:
        warnings.append(
            f"Некорректное количество начальных событий: "
            f"{missing_starts}"
        )

    if missing_ends:
        warnings.append(
            f"Некорректное количество конечных событий: "
            f"{missing_ends}"
        )

    if warnings:
        print("Обнаружены замечания:")

        for warning in warnings:
            print(f"- {warning}")

    else:
        print("Нарушений логической целостности не обнаружено.")

    return len(warnings) == 0


def print_data_summary(df):
    """
    Выводит общую статистику журнала событий.
    """

    print("\n" + "=" * 60)
    print("ОБЩАЯ СТАТИСТИКА ЖУРНАЛА")
    print("=" * 60)

    print(f"Всего событий: {len(df)}")

    print(
        "Количество экземпляров:",
        df["ProcessInstanceId"].nunique()
    )

    print(
        "Количество активностей:",
        df["ActivityName"].nunique()
    )

    print(
        "Количество уникальных исполнителей:",
        df["UserId"].nunique()
    )

    print(
        "Количество версий шаблона:",
        df["TemplateVersion"].nunique()
    )

    print(
        "\nКоличество событий по типам:"
    )

    print(
        df["EventType"].value_counts().to_string()
    )

    print(
        "\nКоличество пустых значений:"
    )

    print(
        df.isna().sum().to_string()
    )

    print("\nПериод журнала:")

    print("Начало:", df["Timestamp"].min())
    print("Окончание:", df["Timestamp"].max())
