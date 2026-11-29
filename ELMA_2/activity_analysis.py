
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"


def analyze_activities(df):
    """
    Анализирует частоту выполнения активностей,
    количество затронутых экземпляров и долю заявок.
    """

    OUTPUT_DIR.mkdir(exist_ok=True)

    total_cases = df["ProcessInstanceId"].nunique()

    print("\n" + "=" * 70)
    print("АНАЛИЗ АКТИВНОСТЕЙ ПРОЦЕССА")
    print("=" * 70)

    # Группируем события по названиям активностей
    grouped = df.groupby("ActivityName", sort=False)

    statistics = []

    for activity_name, group in grouped:

        executions = len(group)

        cases_count = group["ProcessInstanceId"].nunique()

        cases_share = cases_count / total_cases * 100

        average_executions = executions / cases_count

        event_type = group["EventType"].iloc[0]

        statistics.append({
            "ActivityName": activity_name,
            "EventType": event_type,
            "Executions": executions,
            "CasesCount": cases_count,
            "CasesShare": round(cases_share, 2),
            "AvgExecutionsPerCase": round(
                average_executions, 3
            )
        })

    result = pd.DataFrame(statistics)

    # Сортируем по количеству выполнений
    result = result.sort_values(
        "Executions",
        ascending=False
    ).reset_index(drop=True)

    # Выводим таблицу
    print("\nЧАСТОТА ВЫПОЛНЕНИЯ АКТИВНОСТЕЙ:\n")

    print(
        result.to_string(index=False)
    )

    # Отдельно анализируем начальные и конечные события
    print("\n" + "=" * 70)
    print("НАЧАЛЬНЫЕ И КОНЕЧНЫЕ СОБЫТИЯ")
    print("=" * 70)

    starts = result[
        result["EventType"] == "process_started"
    ]

    ends = result[
        result["EventType"] == "process_completed"
    ]

    print("\nНачальные активности:")

    print(
        starts[[
            "ActivityName",
            "Executions",
            "CasesCount",
            "CasesShare"
        ]].to_string(index=False)
    )

    print("\nКонечные активности:")

    print(
        ends[[
            "ActivityName",
            "Executions",
            "CasesCount",
            "CasesShare"
        ]].to_string(index=False)
    )

    # Сохраняем результаты
    output_path = OUTPUT_DIR / "activity_statistics.csv"

    result.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nФайл со статистикой сохранён:")
    print(output_path)

    return result


def analyze_activity_results(df):
    """
    Анализирует бизнес-результаты выполнения заданий.
    """

    print("\n" + "=" * 70)
    print("АНАЛИЗ РЕЗУЛЬТАТОВ ВЫПОЛНЕНИЯ")
    print("=" * 70)

    human_events = df[
        df["EventType"] == "task_completed"
    ]

    print("\nОбщее количество человеческих заданий:",
          len(human_events))

    print("\nРаспределение результатов:")

    print(
        human_events["Result"]
        .value_counts(dropna=False)
        .to_string()
    )

    print("\nРезультаты по активностям:")

    results_by_activity = pd.crosstab(
        human_events["ActivityName"],
        human_events["Result"],
        dropna=False
    )

    print(results_by_activity.to_string())

    return results_by_activity
