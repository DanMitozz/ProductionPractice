
import pandas as pd


# Контрольная дата без часового пояса.
# В data_loader.py даты уже преобразуются в московское время.
DATASET_CUTOFF = pd.Timestamp("2026-07-01 00:00:00")


def analyze_data(df):
    """Формирует дополнительную статистику журнала событий."""

    result = {}

    # Работаем с копией исходного DataFrame.
    data = df.copy()

    required_columns = [
        "ProcessInstanceId",
        "EventIndex",
        "EventType",
        "ActivityName",
        "Timestamp",
        "RequestType",
        "Role"
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in data.columns
    ]

    if missing_columns:
        raise ValueError(
            "Для анализа статистики отсутствуют столбцы: "
            + ", ".join(missing_columns)
        )

    # --------------------------------------------------
    # 1. Подготовка данных
    # --------------------------------------------------

    data["ProcessInstanceId"] = (
        data["ProcessInstanceId"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    data["EventIndex"] = pd.to_numeric(
        data["EventIndex"],
        errors="coerce"
    )

    data["Timestamp"] = pd.to_datetime(
        data["Timestamp"],
        errors="coerce"
    )

    data["_event_type"] = (
        data["EventType"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.lower()
    )

    data = data.sort_values(
        ["ProcessInstanceId", "EventIndex"],
        kind="stable",
        na_position="last"
    )

    # --------------------------------------------------
    # 2. Общая статистика
    # --------------------------------------------------

    result["Количество событий"] = len(data)

    result["Количество процессов"] = (
        data.loc[
            data["ProcessInstanceId"].ne(""),
            "ProcessInstanceId"
        ].nunique()
    )

    # --------------------------------------------------
    # 3. Распределение типов заявок
    # --------------------------------------------------

    result["Типы заявок"] = (
        data["RequestType"]
        .fillna("Не указан")
        .value_counts()
        .rename_axis("Тип заявки")
        .reset_index(name="Количество")
    )

    # --------------------------------------------------
    # 4. Распределение типов событий
    # --------------------------------------------------

    result["Типы событий"] = (
        data["_event_type"]
        .replace("", "Не указан")
        .value_counts()
        .rename_axis("Тип события")
        .reset_index(name="Количество")
    )

    # --------------------------------------------------
    # 5. Распределение ролей
    # --------------------------------------------------

    result["Роли"] = (
        data["Role"]
        .fillna("Не указана")
        .replace("", "Не указана")
        .value_counts()
        .rename_axis("Роль")
        .reset_index(name="Количество")
    )

    # --------------------------------------------------
    # 6. События в пределах контрольной даты
    # --------------------------------------------------

    # События с Timestamp до контрольной даты
    # используются для определения состояния процессов.
    period_data = data[
        data["Timestamp"].notna()
        & (data["Timestamp"] < DATASET_CUTOFF)
        & data["ProcessInstanceId"].ne("")
    ].copy()

    # --------------------------------------------------
    # 7. Незавершённые процессы
    # --------------------------------------------------

    completed_ids = set(
        period_data.loc[
            period_data["_event_type"].eq("process_completed"),
            "ProcessInstanceId"
        ]
    )

    all_ids = set(
        period_data["ProcessInstanceId"]
    )

    unfinished_ids = sorted(
        all_ids - completed_ids
    )

    result["Незавершённые процессы"] = pd.DataFrame({
        "ProcessInstanceId": unfinished_ids
    })

    # --------------------------------------------------
    # 8. Распределение результатов процессов
    # --------------------------------------------------

    process_results = period_data[
        period_data["_event_type"].eq("process_completed")
    ].copy()

    if "Result" in process_results.columns:

        process_results["Result"] = (
            process_results["Result"]
            .fillna("Не указан")
            .replace("", "Не указан")
        )

        result["Результаты процессов"] = (
            process_results
            .groupby("Result")["ProcessInstanceId"]
            .nunique()
            .reset_index(name="Количество процессов")
            .rename(columns={
                "Result": "Результат"
            })
        )

    else:

        result["Результаты процессов"] = pd.DataFrame(
            columns=[
                "Результат",
                "Количество процессов"
            ]
        )

    # --------------------------------------------------
    # 9. События после контрольной даты
    # --------------------------------------------------

    # Не удаляем эти события из исходного журнала.
    # Они отдельно показывают несоответствие
    # заявленной дате окончания наблюдения.

    result["События после среза"] = data[
        data["Timestamp"].notna()
        & (data["Timestamp"] >= DATASET_CUTOFF)
    ].copy()

    # --------------------------------------------------
    # 10. Частота маршрутов
    # --------------------------------------------------

    # Используем task_created, чтобы учитывать
    # фактически запущенные этапы.
    # Повторные попытки сохраняются.

    task_events = period_data[
        period_data["_event_type"].eq("task_created")
    ].copy()

    if not task_events.empty:

        task_events = task_events.sort_values(
            ["ProcessInstanceId", "EventIndex"],
            kind="stable"
        )

        routes = (
            task_events
            .groupby("ProcessInstanceId", sort=False)
            ["ActivityName"]
            .apply(
                lambda values: " -> ".join(
                    values
                    .dropna()
                    .astype(str)
                    .str.strip()
                    .loc[lambda x: x.ne("")]
                )
            )
            .reset_index(name="Маршрут")
        )

        routes = routes[
            routes["Маршрут"].ne("")
        ]

        routes = (
            routes["Маршрут"]
            .value_counts()
            .rename_axis("Маршрут")
            .reset_index(name="Количество процессов")
        )

    else:

        routes = pd.DataFrame(
            columns=[
                "Маршрут",
                "Количество процессов"
            ]
        )

    result["Частота маршрутов"] = routes

    return result
