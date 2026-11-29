
import pandas as pd


# Названия этапов бизнес-процесса
MANAGER_ACTIVITY = "Согласование руководителем"
BUDGET_ACTIVITY = "Согласование бюджета"
EXECUTION_ACTIVITY = "Исполнение заявки"
LEGAL_ACTIVITY = "Проверка договора"


def normalize_value(value):
    """Приводит значение к единому строковому формату."""
    if pd.isna(value):
        return ""

    return str(value).strip().lower()


def add_anomaly(anomalies, process_id, anomaly_type, explanation):
    """Добавляет найденное отклонение."""
    anomalies.append({
        "ProcessInstanceId": process_id,
        "AnomalyType": anomaly_type,
        "Explanation": explanation
    })


def get_accepted_events(group, activity):
    """
    Возвращает успешно завершённые задачи указанного этапа.

    В исходном журнале успешный результат обозначается значением accept.
    """
    activity_key = normalize_value(activity)

    completed = group[
        group["_event_type"].eq("task_completed")
        & group["_result"].eq("accept")
        & group["_activity_key"].eq(activity_key)
    ].copy()

    return completed


def get_execution_events(group):
    """Получает события создания и успешного завершения исполнения."""
    execution = group[
        group["_activity_key"].eq(
            normalize_value(EXECUTION_ACTIVITY)
        )
    ]

    created = execution[
        execution["_event_type"].eq("task_created")
    ].copy()

    completed = execution[
        execution["_event_type"].eq("task_completed")
        & execution["_result"].eq("accept")
    ].copy()

    return created, completed


def get_first_execution_index(created, completed):
    """
    Определяет начало исполнения.

    Сначала используется первое событие task_created.
    Если оно отсутствует, используется первое успешное завершение.
    """
    if not created.empty:
        return created["EventIndex"].min()

    if not completed.empty:
        return completed["EventIndex"].min()

    return None


def get_process_result(group):
    """Определяет результат завершения процесса."""
    completed = group[
        group["_event_type"].eq("process_completed")
    ]

    if completed.empty:
        return ""

    results = completed["_result"]

    if results.eq("fulfilled").any():
        return "fulfilled"

    if results.eq("rejected").any():
        return "rejected"

    return ""


def get_request_type(group):
    """Определяет тип заявки."""
    values = group["RequestType"].apply(normalize_value)
    values = values[values.ne("")]

    if values.empty:
        return ""

    return values.iloc[0]


def build_route(group):
    """
    Формирует последовательность этапов процесса.

    Используются события создания задач.
    Повторные прохождения этапов сохраняются.
    """
    task_events = group[
        group["_event_type"].eq("task_created")
    ].copy()

    if task_events.empty:
        task_events = group.copy()

    activities = (
        task_events
        .sort_values("EventIndex", kind="stable")["ActivityName"]
        .dropna()
        .astype(str)
        .str.strip()
        .tolist()
    )

    return " -> ".join(
        activity for activity in activities if activity
    )


def check_approval_before_execution(
    anomalies,
    process_id,
    execution_index,
    approval_events,
    anomaly_type,
    explanation
):
    """Проверяет, было ли принятое согласование до исполнения."""
    if execution_index is None:
        return

    if approval_events.empty:
        add_anomaly(
            anomalies,
            process_id,
            anomaly_type,
            (
                explanation
                + " В журнале отсутствует принятое согласование."
            )
        )
        return

    prior_approvals = approval_events[
        approval_events["EventIndex"] < execution_index
    ]

    if prior_approvals.empty:
        first_approval_index = approval_events["EventIndex"].min()

        add_anomaly(
            anomalies,
            process_id,
            anomaly_type,
            (
                explanation
                + f" Начало исполнения зафиксировано на событии "
                f"EventIndex={execution_index}, а принятое "
                f"согласование — на событии "
                f"EventIndex={first_approval_index}."
            )
        )


def analyze_routes(df):
    """
    Анализирует последовательность этапов бизнес-процессов.

    Проверяются:
    1. Успешное завершение без принятого согласования руководителя.
    2. Исполнение до согласования руководителя.
    3. Исполнение до согласования бюджета.
    4. Исполнение договорной заявки до юридической проверки.

    Порядок событий определяется по EventIndex.

    Возвращает:
    - anomalies_df — таблицу структурных отклонений;
    - routes_df — таблицу маршрутов процессов.
    """
    required_columns = [
        "ProcessInstanceId",
        "EventIndex",
        "EventType",
        "ActivityName",
        "Result",
        "RequestType"
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            "Для анализа маршрутов отсутствуют столбцы: "
            + ", ".join(missing_columns)
        )

    empty_anomalies = pd.DataFrame(
        columns=[
            "ProcessInstanceId",
            "AnomalyType",
            "Explanation"
        ]
    )

    empty_routes = pd.DataFrame(
        columns=[
            "ProcessInstanceId",
            "RequestType",
            "ProcessResult",
            "Route"
        ]
    )

    if df.empty:
        return empty_anomalies, empty_routes

    valid_df = df.copy()

    # Удаляем события без идентификатора процесса.
    valid_df["ProcessInstanceId"] = (
        valid_df["ProcessInstanceId"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    valid_df = valid_df[
        valid_df["ProcessInstanceId"].ne("")
    ].copy()

    # EventIndex должен быть числовым.
    valid_df["EventIndex"] = pd.to_numeric(
        valid_df["EventIndex"],
        errors="coerce"
    )

    valid_df = valid_df.dropna(
        subset=["EventIndex"]
    ).copy()

    if valid_df.empty:
        return empty_anomalies, empty_routes

    # Нормализуем значения для сравнений.
    # Исходные ActivityName при этом сохраняются.
    valid_df["_event_type"] = (
        valid_df["EventType"].apply(normalize_value)
    )

    valid_df["_activity_key"] = (
        valid_df["ActivityName"].apply(normalize_value)
    )

    valid_df["_result"] = (
        valid_df["Result"].apply(normalize_value)
    )

    anomalies = []
    routes = []

    # Анализ каждого процесса отдельно.
    for process_id, group in valid_df.groupby(
        "ProcessInstanceId",
        sort=False
    ):
        group = group.sort_values(
            "EventIndex",
            kind="stable"
        ).copy()

        # 1. Основные характеристики процесса.
        request_type = get_request_type(group)
        process_result = get_process_result(group)
        fulfilled = process_result == "fulfilled"

        route = build_route(group)

        routes.append({
            "ProcessInstanceId": process_id,
            "RequestType": request_type,
            "ProcessResult": process_result,
            "Route": route
        })

        # 2. Получаем принятые согласования.
        manager_events = get_accepted_events(
            group,
            MANAGER_ACTIVITY
        )

        budget_events = get_accepted_events(
            group,
            BUDGET_ACTIVITY
        )

        legal_events = get_accepted_events(
            group,
            LEGAL_ACTIVITY
        )

        # 3. Получаем события исполнения.
        execution_created, execution_completed = (
            get_execution_events(group)
        )

        execution_index = get_first_execution_index(
            execution_created,
            execution_completed
        )

        # 4. Успешный процесс без согласования руководителя.
        if fulfilled and manager_events.empty:
            add_anomaly(
                anomalies,
                process_id,
                "missing_manager_approval",
                (
                    "Процесс завершился успешно, но в журнале "
                    "отсутствует принятое согласование руководителя."
                )
            )

        # 5. Исполнение до согласования руководителя.
        if (
            execution_index is not None
            and not manager_events.empty
        ):
            check_approval_before_execution(
                anomalies,
                process_id,
                execution_index,
                manager_events,
                "execution_before_manager_approval",
                (
                    "Исполнение заявки началось "
                    "до принятого согласования руководителя."
                )
            )

        # 6. Исполнение до согласования бюджета.
        if execution_index is not None:
            check_approval_before_execution(
                anomalies,
                process_id,
                execution_index,
                budget_events,
                "execution_before_budget",
                (
                    "Исполнение заявки началось "
                    "до принятого согласования бюджета."
                )
            )

        # 7. Юридическая проверка договорных заявок.
        if (
            request_type == "contract"
            and execution_index is not None
        ):
            check_approval_before_execution(
                anomalies,
                process_id,
                execution_index,
                legal_events,
                "execution_before_legal",
                (
                    "Исполнение договорной заявки началось "
                    "до принятой юридической проверки."
                )
            )

    # 8. Формируем итоговые таблицы.
    anomalies_df = pd.DataFrame(
        anomalies,
        columns=[
            "ProcessInstanceId",
            "AnomalyType",
            "Explanation"
        ]
    )

    routes_df = pd.DataFrame(
        routes,
        columns=[
            "ProcessInstanceId",
            "RequestType",
            "ProcessResult",
            "Route"
        ]
    )

    # Удаляем только полные дубликаты.
    anomalies_df = anomalies_df.drop_duplicates(
        subset=[
            "ProcessInstanceId",
            "AnomalyType",
            "Explanation"
        ]
    ).reset_index(drop=True)

    routes_df = routes_df.reset_index(drop=True)

    return anomalies_df, routes_df
