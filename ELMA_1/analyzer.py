
from pathlib import Path
from copy import copy

import pandas as pd

from data_loader import load_data, check_data_quality
from route_analysis import analyze_routes
from duration_analysis import analyze_durations
from data_quality import analyze_data


ANOMALY_COLUMNS = [
    "ProcessInstanceId",
    "AnomalyType",
    "Explanation"
]


# ------------------------------------------------------
# Подготовка структурных аномалий
# ------------------------------------------------------

def prepare_anomalies(anomalies_df):
    """Проверяет и подготавливает таблицу структурных аномалий."""

    if not isinstance(anomalies_df, pd.DataFrame):
        raise TypeError(
            "Таблица структурных отклонений должна быть DataFrame."
        )

    if anomalies_df.empty:
        return pd.DataFrame(columns=ANOMALY_COLUMNS)

    missing_columns = [
        column
        for column in ANOMALY_COLUMNS
        if column not in anomalies_df.columns
    ]

    if missing_columns:
        raise ValueError(
            "В таблице аномалий отсутствуют столбцы: "
            + ", ".join(missing_columns)
        )

    result = anomalies_df[ANOMALY_COLUMNS].copy()

    result["ProcessInstanceId"] = (
        result["ProcessInstanceId"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    result["AnomalyType"] = (
        result["AnomalyType"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    result["Explanation"] = (
        result["Explanation"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    # Удаляем записи без обязательных значений.
    result = result[
        result["ProcessInstanceId"].ne("")
        & result["AnomalyType"].ne("")
        & result["Explanation"].ne("")
    ].copy()

    # Удаляем только полные дубликаты.
    result = result.drop_duplicates(
        subset=ANOMALY_COLUMNS
    )

    return result.reset_index(drop=True)


# ------------------------------------------------------
# Преобразование значений в bool
# ------------------------------------------------------

def convert_to_bool(value):
    """Безопасно преобразует значение в логический тип."""

    if pd.isna(value):
        return False

    if isinstance(value, bool):
        return value

    if isinstance(value, (int, float)):
        return value != 0

    value = str(value).strip().lower()

    return value in {
        "true",
        "1",
        "yes",
        "да"
    }


# ------------------------------------------------------
# Подготовка кандидатов по продолжительности
# ------------------------------------------------------

def prepare_duration_candidates(durations_df):
    """
    Формирует отдельную таблицу статистических кандидатов
    по продолжительности задач.
    """

    if not isinstance(durations_df, pd.DataFrame):
        raise TypeError(
            "Таблица продолжительности должна быть DataFrame."
        )

    columns = [
        "ProcessInstanceId",
        "TaskId",
        "AnomalyType",
        "ActivityName",
        "WorkingHours",
        "P95",
        "Explanation"
    ]

    if durations_df.empty:
        return pd.DataFrame(columns=columns)

    required_columns = [
        "ProcessInstanceId",
        "ActivityName",
        "WorkingHours",
        "P95",
        "IsCandidate"
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in durations_df.columns
    ]

    if missing_columns:
        raise ValueError(
            "В таблице продолжительности отсутствуют столбцы: "
            + ", ".join(missing_columns)
        )

    candidate_mask = durations_df["IsCandidate"].apply(
        convert_to_bool
    )

    candidates = durations_df[
        candidate_mask
    ].copy()

    if candidates.empty:
        return pd.DataFrame(columns=columns)

    result = []

    has_task_id = "TaskId" in candidates.columns

    for _, row in candidates.iterrows():

        process_id = row["ProcessInstanceId"]
        activity = row["ActivityName"]
        working_hours = row["WorkingHours"]
        p95 = row["P95"]

        if pd.isna(process_id):
            continue

        process_id = str(process_id).strip()

        if not process_id:
            continue

        if pd.isna(activity):
            activity = "Неизвестный этап"
        else:
            activity = str(activity).strip()

        if pd.isna(working_hours) or pd.isna(p95):
            continue

        task_id = ""

        if has_task_id and pd.notna(row["TaskId"]):
            task_id = str(row["TaskId"]).strip()

        try:
            working_hours = float(working_hours)
            p95 = float(p95)
        except (TypeError, ValueError):
            continue

        result.append({
            "ProcessInstanceId": process_id,
            "TaskId": task_id,
            "AnomalyType": "long_task_duration",
            "ActivityName": activity,
            "WorkingHours": working_hours,
            "P95": p95,
            "Explanation": (
                f"Этап «{activity}» занял "
                f"{working_hours:.2f} рабочих часов. "
                f"Это больше 95-го процентиля "
                f"для данного этапа ({p95:.2f} ч.). "
                "Статистический кандидат, требуется проверка."
            )
        })

    result_df = pd.DataFrame(
        result,
        columns=columns
    )

    if result_df.empty:
        return result_df

    # Разные задачи одного процесса не объединяются.
    if has_task_id:

        has_valid_task_id = (
            result_df["TaskId"].notna()
            & result_df["TaskId"].astype(str).str.strip().ne("")
        )

        with_task_id = result_df[
            has_valid_task_id
        ].drop_duplicates(
            subset=[
                "ProcessInstanceId",
                "TaskId",
                "AnomalyType"
            ]
        )

        without_task_id = result_df[
            ~has_valid_task_id
        ].drop_duplicates(
            subset=[
                "ProcessInstanceId",
                "ActivityName",
                "WorkingHours",
                "P95"
            ]
        )

        result_df = pd.concat(
            [with_task_id, without_task_id],
            ignore_index=True
        )

    else:

        result_df = result_df.drop_duplicates(
            subset=[
                "ProcessInstanceId",
                "ActivityName",
                "WorkingHours",
                "P95"
            ]
        )

    return result_df.reset_index(drop=True)


# ------------------------------------------------------
# Подготовка названий листов Excel
# ------------------------------------------------------

def prepare_sheet_name(name, used_names):
    """Создаёт допустимое уникальное название листа Excel."""

    invalid_characters = [
        ":", "\\", "/", "?", "*", "[", "]"
    ]

    name = str(name)

    for character in invalid_characters:
        name = name.replace(character, "_")

    name = name[:31]

    if not name:
        name = "Лист"

    original_name = name
    counter = 1

    while name.lower() in used_names:

        suffix = f"_{counter}"

        name = (
            original_name[:31 - len(suffix)]
            + suffix
        )

        counter += 1

    used_names.add(name.lower())

    return name


# ------------------------------------------------------
# Форматирование Excel
# ------------------------------------------------------

def format_excel(writer):
    """Настраивает внешний вид всех листов Excel."""

    for worksheet in writer.book.worksheets:

        worksheet.freeze_panes = "A2"

        if worksheet.max_row > 1 and worksheet.max_column > 0:
            worksheet.auto_filter.ref = worksheet.dimensions

        for column in worksheet.columns:

            max_length = 0
            column_letter = column[0].column_letter

            for cell in column:

                if cell.value is not None:
                    max_length = max(
                        max_length,
                        len(str(cell.value))
                    )

            worksheet.column_dimensions[
                column_letter
            ].width = min(max_length + 2, 55)

        # Выделяем заголовки столбцов.
        for cell in worksheet[1]:

            font = copy(cell.font)
            font.bold = True
            cell.font = font


# ------------------------------------------------------
# Основной анализ
# ------------------------------------------------------

def run_analysis(input_file, output_folder):
    """
    Выполняет полный анализ журнала событий
    и формирует итоговые файлы:

    - anomalies.csv
    - analysis.xlsx
    """

    output_path = Path(output_folder).resolve()

    output_path.mkdir(
        parents=True,
        exist_ok=True
    )

    # 1. Загрузка исходных данных.
    df = load_data(input_file)

    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(
            "Исходный файл не содержит событий."
        )

    if "ProcessInstanceId" not in df.columns:
        raise ValueError(
            "В исходном файле отсутствует ProcessInstanceId."
        )

    # 2. Проверка качества данных.
    quality_df = check_data_quality(df)

    if quality_df is None:
        quality_df = pd.DataFrame()

    if not isinstance(quality_df, pd.DataFrame):
        raise TypeError(
            "Модуль проверки качества вернул неправильный формат данных."
        )

    # 3. Анализ последовательности этапов.
    route_result = analyze_routes(df)

    if (
        not isinstance(route_result, tuple)
        or len(route_result) != 2
    ):
        raise ValueError(
            "analyze_routes должна возвращать две таблицы: "
            "аномалии и маршруты."
        )

    route_anomalies, routes_df = route_result

    if not isinstance(route_anomalies, pd.DataFrame):
        raise TypeError(
            "Таблица аномалий маршрутов должна быть DataFrame."
        )

    if not isinstance(routes_df, pd.DataFrame):
        raise TypeError(
            "Таблица маршрутов должна быть DataFrame."
        )

    # 4. Анализ продолжительности задач.
    duration_result = analyze_durations(df)

    if (
        not isinstance(duration_result, tuple)
        or len(duration_result) != 2
    ):
        raise ValueError(
            "analyze_durations должна возвращать две таблицы: "
            "продолжительность и открытые задачи."
        )

    durations_df, open_tasks_df = duration_result

    if durations_df is None:
        durations_df = pd.DataFrame()

    if open_tasks_df is None:
        open_tasks_df = pd.DataFrame()

    if not isinstance(durations_df, pd.DataFrame):
        raise TypeError(
            "Таблица продолжительности должна быть DataFrame."
        )

    if not isinstance(open_tasks_df, pd.DataFrame):
        raise TypeError(
            "Таблица открытых задач должна быть DataFrame."
        )

    # 5. Дополнительная статистика.
    statistics = analyze_data(df)

    if statistics is None:
        statistics = {}

    if not isinstance(statistics, dict):
        raise TypeError(
            "Модуль дополнительной статистики должен возвращать словарь."
        )

    # 6. Подготовка структурных аномалий.
    anomalies_df = prepare_anomalies(route_anomalies)

    # 7. Подготовка кандидатов по длительности.
    duration_candidates_df = prepare_duration_candidates(
        durations_df
    )

    # 8. Статистика структурных отклонений.
    anomaly_counts = (
        anomalies_df["AnomalyType"]
        .value_counts()
        .to_dict()
    )

    unique_anomaly_processes = (
        anomalies_df["ProcessInstanceId"].nunique()
    )

    print("\nСТРУКТУРНЫЕ ОТКЛОНЕНИЯ")
    print("----------------------")

    for anomaly_type, count in sorted(anomaly_counts.items()):
        print(f"{anomaly_type}: {count}")

    print(f"Всего записей: {len(anomalies_df)}")
    print(
        "Уникальных процессов:",
        unique_anomaly_processes
    )

    print("\nКАНДИДАТЫ ПО ДЛИТЕЛЬНОСТИ")
    print("------------------------")
    print(
        "Всего кандидатов:",
        len(duration_candidates_df)
    )

    # 9. Формирование CSV.
    csv_path = output_path / "anomalies.csv"

    anomalies_df.to_csv(
        csv_path,
        index=False,
        columns=ANOMALY_COLUMNS,
        encoding="utf-8-sig"
    )

    # 10. Формирование Excel.
    excel_path = output_path / "analysis.xlsx"

    used_sheet_names = set()

    main_tables = {
        "Аномалии": anomalies_df,
        "Кандидаты длительности": duration_candidates_df,
        "Качество данных": quality_df,
        "Продолжительность": durations_df,
        "Открытые задачи": open_tasks_df,
        "Маршруты процессов": routes_df
    }

    with pd.ExcelWriter(
        excel_path,
        engine="openpyxl"
    ) as writer:

        for name, table in main_tables.items():

            sheet_name = prepare_sheet_name(
                name,
                used_sheet_names
            )

            table.to_excel(
                writer,
                sheet_name=sheet_name,
                index=False
            )

        # Дополнительная статистика.
        for name, table in statistics.items():

            if isinstance(table, pd.DataFrame):

                sheet_name = prepare_sheet_name(
                    str(name),
                    used_sheet_names
                )

                table.to_excel(
                    writer,
                    sheet_name=sheet_name,
                    index=False
                )

        format_excel(writer)

    # 11. Итоговая статистика.
    valid_process_ids = (
        df["ProcessInstanceId"]
        .fillna("")
        .astype(str)
        .str.strip()
        .replace("", pd.NA)
    )

    result = {
        "events": len(df),

        "processes": valid_process_ids.nunique(),

        "anomalies": len(anomalies_df),

        "unique_anomaly_processes": unique_anomaly_processes,

        "anomaly_counts": anomaly_counts,

        "duration_candidates": len(duration_candidates_df),

        "open_tasks": len(open_tasks_df),

        "output_folder": str(output_path),

        "csv": str(csv_path),

        "excel": str(excel_path)
    }

    return result
