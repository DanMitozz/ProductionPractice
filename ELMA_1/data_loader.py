
import pandas as pd


REQUIRED_COLUMNS = [
    "ProcessInstanceId",
    "EventIndex",
    "EventType",
    "ActivityName",
    "TaskId",
    "Timestamp",
    "UserId",
    "Role",
    "Status",
    "Result",
    "RequestType",
    "Amount",
]


def load_data(file_path):
    """Загружает журнал событий из CSV и выполняет подготовку данных."""

    try:
        df = pd.read_csv(
            file_path,
            encoding="utf-8-sig",
            sep=",",
            dtype={"ProcessInstanceId": "string"},
            low_memory=False
        )
    except Exception as error:
        raise ValueError(
            f"Не удалось прочитать CSV: {error}"
        ) from error

    # Удаляем пробелы из названий столбцов.
    df.columns = df.columns.astype(str).str.strip()

    # Проверяем наличие обязательных столбцов.
    missing_columns = [
        column
        for column in REQUIRED_COLUMNS
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            "В файле отсутствуют обязательные столбцы:\n"
            + ", ".join(missing_columns)
        )

    if df.empty:
        raise ValueError("Файл не содержит записей.")

    # Удаляем пробелы по краям идентификаторов.
    df["ProcessInstanceId"] = (
        df["ProcessInstanceId"]
        .astype("string")
        .str.strip()
        .replace("", pd.NA)
    )

    df["TaskId"] = (
        df["TaskId"]
        .astype("string")
        .str.strip()
        .replace("", pd.NA)
    )

    # Очищаем текстовые поля, не изменяя исходный смысл значений.
    text_columns = [
        "EventType",
        "ActivityName",
        "UserId",
        "Role",
        "Status",
        "Result",
        "RequestType"
    ]

    for column in text_columns:
        df[column] = (
            df[column]
            .astype("string")
            .str.strip()
        )

    # Преобразуем EventIndex в число.
    df["EventIndex"] = pd.to_numeric(
        df["EventIndex"],
        errors="coerce"
    )

    # EventIndex должен содержать целые числа.
    invalid_event_index = (
        df["EventIndex"].notna()
        & (df["EventIndex"] % 1 != 0)
    )

    df.loc[invalid_event_index, "EventIndex"] = pd.NA

    # Преобразуем даты в московское время.
    # Внутри программы время хранится без часового пояса.
    try:
        df["Timestamp"] = (
            pd.to_datetime(
                df["Timestamp"],
                errors="coerce",
                utc=True
            )
            .dt.tz_convert("Europe/Moscow")
            .dt.tz_localize(None)
        )
    except Exception as error:
        raise ValueError(
            f"Ошибка преобразования дат: {error}"
        ) from error

    # Преобразуем сумму в числовой формат.
    df["Amount"] = pd.to_numeric(
        df["Amount"],
        errors="coerce"
    )

    # Сортируем события по процессу и номеру события.
    # События без ProcessInstanceId остаются в таблице.
    df = df.sort_values(
        ["ProcessInstanceId", "EventIndex"],
        kind="stable",
        na_position="last"
    ).reset_index(drop=True)

    return df


def check_data_quality(df):
    """Проверяет базовое качество исходных данных."""

    results = []

    def add_check(name, value, details=""):
        results.append({
            "Проверка": name,
            "Количество": int(value),
            "Описание": details
        })

    # Общее количество событий.
    add_check(
        "Всего событий",
        len(df)
    )

    # Количество уникальных процессов.
    add_check(
        "Всего процессов",
        df["ProcessInstanceId"].nunique()
    )

    # Дубликаты EventId.
    if "EventId" in df.columns:
        event_ids = (
            df["EventId"]
            .dropna()
            .astype(str)
            .str.strip()
        )

        add_check(
            "Дубликаты EventId",
            event_ids.duplicated().sum(),
            "Проверяется уникальность идентификаторов событий"
        )
    else:
        add_check(
            "Дубликаты EventId",
            0,
            "Колонка EventId отсутствует в исходном файле"
        )

    # Пустые идентификаторы процессов.
    add_check(
        "Пустые ProcessInstanceId",
        df["ProcessInstanceId"].isna().sum(),
        "Такие записи нельзя однозначно отнести к процессу"
    )

    # Некорректные даты.
    add_check(
        "Некорректные даты",
        df["Timestamp"].isna().sum(),
        "Количество дат, которые не удалось преобразовать"
    )

    # Некорректные номера событий.
    add_check(
        "Некорректные EventIndex",
        df["EventIndex"].isna().sum(),
        "Учитываются пустые, нечисловые и нецелые значения"
    )

    # Дубликаты EventIndex внутри процесса.
    valid_indexes = df[
        df["ProcessInstanceId"].notna()
        & df["EventIndex"].notna()
    ]

    duplicate_indexes = valid_indexes.duplicated(
        subset=[
            "ProcessInstanceId",
            "EventIndex"
        ]
    ).sum()

    add_check(
        "Дубликаты EventIndex внутри процесса",
        duplicate_indexes,
        "Проверяются записи с заполненными ID процесса и EventIndex"
    )

    # Пустые TaskId.
    add_check(
        "Пустые TaskId",
        df["TaskId"].isna().sum(),
        "Пустой TaskId допустим у событий, не связанных с задачами"
    )

    # Некорректные суммы.
    add_check(
        "Некорректные Amount",
        df["Amount"].isna().sum(),
        "Количество пустых или нечисловых значений суммы"
    )

    # Несогласованность RequestType внутри процесса.
    valid_requests = df[
        df["ProcessInstanceId"].notna()
        & df["RequestType"].notna()
    ].copy()

    request_counts = (
        valid_requests
        .groupby("ProcessInstanceId")["RequestType"]
        .nunique()
    )

    inconsistent_requests = (
        request_counts > 1
    ).sum()

    add_check(
        "Несогласованные RequestType",
        inconsistent_requests,
        "Количество процессов с несколькими типами заявок"
    )

    # Несогласованность Amount внутри процесса.
    valid_amounts = df[
        df["ProcessInstanceId"].notna()
        & df["Amount"].notna()
    ].copy()

    amount_counts = (
        valid_amounts
        .groupby("ProcessInstanceId")["Amount"]
        .nunique()
    )

    inconsistent_amounts = (
        amount_counts > 1
    ).sum()

    add_check(
        "Несогласованные Amount",
        inconsistent_amounts,
        "Количество процессов с несколькими значениями суммы"
    )

    return pd.DataFrame(results)
