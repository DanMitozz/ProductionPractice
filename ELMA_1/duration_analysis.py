
import pandas as pd


# Дата отсечения анализируемого периода.
# Время указано по Москве, без часового пояса.
CUTOFF = pd.Timestamp("2026-07-01 00:00:00")

# Рабочий график.
WORK_START_HOUR = 9
WORK_END_HOUR = 18


DURATION_COLUMNS = [
    "ProcessInstanceId",
    "TaskId",
    "ActivityName",
    "Start",
    "End",
    "WorkingHours",
    "P95",
    "IsCandidate"
]

OPEN_TASK_COLUMNS = [
    "ProcessInstanceId",
    "TaskId",
    "ActivityName",
    "CreatedAt",
    "CutoffAt",
    "ElapsedWorkingHours",
    "Status"
]


def working_hours(start, end):
    """
    Рассчитывает количество рабочих часов между датами.

    Рабочие дни: понедельник — пятница.
    Рабочее время: 09:00–18:00.
    Праздники и обеденные перерывы не учитываются.
    """

    if pd.isna(start) or pd.isna(end):
        return None

    start = pd.Timestamp(start)
    end = pd.Timestamp(end)

    if start > end:
        return None

    if start == end:
        return 0.0

    total_seconds = 0

    current = start.normalize()
    last = end.normalize()

    while current <= last:

        # Проверяем, является ли день рабочим.
        if current.weekday() < 5:

            day_start = current + pd.Timedelta(
                hours=WORK_START_HOUR
            )

            day_end = current + pd.Timedelta(
                hours=WORK_END_HOUR
            )

            interval_start = max(
                start,
                day_start
            )

            interval_end = min(
                end,
                day_end
            )

            if interval_end > interval_start:
                total_seconds += (
                    interval_end - interval_start
                ).total_seconds()

        current += pd.Timedelta(days=1)

    return round(total_seconds / 3600, 2)


def get_valid_completion(
    created_index,
    created_at,
    completed,
    used_completions,
    cutoff
):
    """
    Находит первое корректное завершение задачи после создания.

    Условия:
    - EventIndex завершения больше EventIndex создания;
    - Timestamp завершения не раньше Timestamp создания;
    - Timestamp завершения не позже даты отсечения;
    - одно завершение нельзя использовать повторно.
    """

    for completion_id, row in completed.iterrows():

        if completion_id in used_completions:
            continue

        event_index = row["EventIndex"]
        timestamp = row["Timestamp"]

        if pd.isna(event_index) or pd.isna(timestamp):
            continue

        timestamp = pd.Timestamp(timestamp)

        if event_index <= created_index:
            continue

        if timestamp < created_at:
            continue

        if timestamp > cutoff:
            continue

        used_completions.add(completion_id)

        return timestamp

    return None


def analyze_durations(df):
    """
    Анализирует продолжительность задач бизнес-процессов.

    Для каждой задачи:
    1. Находит событие task_created.
    2. Находит соответствующее task_completed.
    3. Рассчитывает рабочее время.
    4. Если задача не завершена к дате отсечения,
       рассчитывает нижнюю границу её длительности.
    5. Рассчитывает P95 отдельно для каждого этапа.
    6. Выделяет статистических кандидатов.

    Возвращает:
    - durations_df — завершённые задачи с длительностью;
    - open_tasks_df — незавершённые на дату отсечения задачи.
    """

    required_columns = [
        "ProcessInstanceId",
        "TaskId",
        "EventIndex",
        "EventType",
        "ActivityName",
        "Timestamp"
    ]

    # 1. Проверка исходных столбцов.
    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            "Для анализа длительности отсутствуют столбцы: "
            + ", ".join(missing_columns)
        )

    if df.empty:
        return (
            pd.DataFrame(columns=DURATION_COLUMNS),
            pd.DataFrame(columns=OPEN_TASK_COLUMNS)
        )

    # 2. Подготовка событий.
    task_events = df.copy()

    # Удаляем пробелы по краям идентификаторов.
    task_events["ProcessInstanceId"] = (
        task_events["ProcessInstanceId"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    task_events["TaskId"] = (
        task_events["TaskId"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    # Нормализуем тип события.
    task_events["_event_type"] = (
        task_events["EventType"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.lower()
    )

    # Очищаем название этапа.
    task_events["ActivityName"] = (
        task_events["ActivityName"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    # Преобразуем EventIndex в число.
    task_events["EventIndex"] = pd.to_numeric(
        task_events["EventIndex"],
        errors="coerce"
    )

    # Преобразуем даты.
    task_events["Timestamp"] = pd.to_datetime(
        task_events["Timestamp"],
        errors="coerce"
    )

    # Оставляем только события создания и завершения задач.
    task_events = task_events[
        task_events["_event_type"].isin([
            "task_created",
            "task_completed"
        ])
    ].copy()

    # Для анализа необходимы ID процесса, ID задачи,
    # номер события и корректная временная метка.
    task_events = task_events[
        task_events["ProcessInstanceId"].ne("")
        & task_events["TaskId"].ne("")
    ].copy()

    task_events = task_events.dropna(
        subset=[
            "EventIndex",
            "Timestamp"
        ]
    ).copy()

    if task_events.empty:
        return (
            pd.DataFrame(columns=DURATION_COLUMNS),
            pd.DataFrame(columns=OPEN_TASK_COLUMNS)
        )

    # 3. Анализ каждой задачи.
    durations = []
    open_tasks = []

    task_events = task_events.sort_values(
        [
            "ProcessInstanceId",
            "TaskId",
            "EventIndex"
        ],
        kind="stable"
    )

    for (process_id, task_id), group in task_events.groupby(
        ["ProcessInstanceId", "TaskId"],
        sort=False
    ):

        group = group.sort_values(
            "EventIndex",
            kind="stable"
        )

        created = group[
            group["_event_type"].eq("task_created")
        ]

        completed = group[
            group["_event_type"].eq("task_completed")
        ]

        if created.empty:
            continue

        # Каждое завершение можно использовать только один раз.
        used_completions = set()

        # Обрабатываем каждое событие создания задачи.
        for created_id, created_row in created.iterrows():

            start = created_row["Timestamp"]

            if pd.isna(start):
                continue

            start = pd.Timestamp(start)

            # События, созданные после даты отсечения,
            # не относятся к анализируемому периоду.
            if start >= CUTOFF:
                continue

            created_index = created_row["EventIndex"]

            activity = created_row["ActivityName"]

            if not activity:
                activity = "Неизвестный этап"

            # 4. Поиск соответствующего завершения.
            end = get_valid_completion(
                created_index,
                start,
                completed,
                used_completions,
                CUTOFF
            )

            # 5. Обработка незавершённой задачи.
            if end is None:

                elapsed_hours = working_hours(
                    start,
                    CUTOFF
                )

                open_tasks.append({
                    "ProcessInstanceId": process_id,
                    "TaskId": task_id,
                    "ActivityName": activity,
                    "CreatedAt": start,
                    "CutoffAt": CUTOFF,
                    "ElapsedWorkingHours": elapsed_hours,
                    "Status": "Не завершена на дату отсечения"
                })

                continue

            # 6. Обработка завершённой задачи.
            hours = working_hours(
                start,
                end
            )

            if hours is None:
                continue

            durations.append({
                "ProcessInstanceId": process_id,
                "TaskId": task_id,
                "ActivityName": activity,
                "Start": start,
                "End": end,
                "WorkingHours": hours
            })

    # 7. Формирование таблиц.
    durations_df = pd.DataFrame(
        durations,
        columns=[
            "ProcessInstanceId",
            "TaskId",
            "ActivityName",
            "Start",
            "End",
            "WorkingHours"
        ]
    )

    open_tasks_df = pd.DataFrame(
        open_tasks,
        columns=OPEN_TASK_COLUMNS
    )

    # 8. Расчёт 95-го процентиля.
    if durations_df.empty:

        durations_df["P95"] = pd.Series(
            dtype="float64"
        )

        durations_df["IsCandidate"] = pd.Series(
            dtype="bool"
        )

        return (
            durations_df[DURATION_COLUMNS],
            open_tasks_df
        )

    thresholds = (
        durations_df
        .groupby("ActivityName")["WorkingHours"]
        .quantile(0.95)
        .rename("P95")
    )

    durations_df = durations_df.join(
        thresholds,
        on="ActivityName"
    )

    # 9. Выделение статистических кандидатов.
    durations_df["IsCandidate"] = (
        durations_df["WorkingHours"]
        > durations_df["P95"]
    )

    # 10. Возвращение результатов.
    return (
        durations_df[DURATION_COLUMNS].reset_index(drop=True),
        open_tasks_df.reset_index(drop=True)
    )
