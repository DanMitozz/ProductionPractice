
from pathlib import Path
from collections import defaultdict

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"


def analyze_transitions(df):
    """
    Определяет непосредственно следующие активности
    внутри каждого экземпляра процесса.
    """

    OUTPUT_DIR.mkdir(exist_ok=True)

    print("\n" + "=" * 70)
    print("АНАЛИЗ ПЕРЕХОДОВ МЕЖДУ АКТИВНОСТЯМИ")
    print("=" * 70)

    # Сортируем события по числовому EventIndex
    df = df.sort_values(
        ["ProcessInstanceId", "EventIndex"]
    )

    transition_counts = defaultdict(int)
    transition_cases = defaultdict(set)

    # Формируем последовательности для каждого экземпляра
    for process_id, group in df.groupby(
        "ProcessInstanceId",
        sort=False
    ):

        activities = group["ActivityName"].tolist()

        # Считаем только непосредственно следующие события
        for source, target in zip(
            activities[:-1],
            activities[1:]
        ):

            pair = (source, target)

            transition_counts[pair] += 1
            transition_cases[pair].add(process_id)

    # Формируем таблицу переходов
    records = []

    for (source, target), count in transition_counts.items():

        cases_count = len(transition_cases[(source, target)])

        records.append({
            "SourceActivity": source,
            "TargetActivity": target,
            "TransitionExecutions": count,
            "CasesCount": cases_count
        })

    result = pd.DataFrame(records)

    result = result.sort_values(
        "TransitionExecutions",
        ascending=False
    ).reset_index(drop=True)

    total_cases = df["ProcessInstanceId"].nunique()

    result["CasesShare"] = (
        result["CasesCount"] / total_cases * 100
    ).round(2)

    # Сохраняем CSV строго по шаблону задания
    template_result = result[
        ["SourceActivity", "TargetActivity"]
    ]

    template_path = OUTPUT_DIR / "student_transitions.csv"

    template_result.to_csv(
        template_path,
        index=False,
        encoding="utf-8-sig"
    )

    # Дополнительная подробная статистика переходов
    statistics_path = OUTPUT_DIR / "transition_statistics.csv"

    result.to_csv(
        statistics_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nНАЙДЕННЫЕ ПЕРЕХОДЫ:\n")

    print(result.to_string(index=False))

    print("\nКоличество уникальных переходов:", len(result))

    print("\nФайл переходов по шаблону:")
    print(template_path)

    print("\nПодробная статистика:")
    print(statistics_path)

    return result


def analyze_branches(transitions):
    """
    Анализирует развилки:
    определяет, сколько различных продолжений
    наблюдается после каждой активности.
    """

    print("\n" + "=" * 70)
    print("АНАЛИЗ РАЗВИЛОК ПРОЦЕССА")
    print("=" * 70)

    branches = (
        transitions
        .groupby("SourceActivity")
        .agg(
            NumberOfTargets=("TargetActivity", "nunique"),
            TotalTransitions=("TransitionExecutions", "sum")
        )
        .reset_index()
    )

    # Оставляем активности с несколькими продолжениями
    branches = branches[
        branches["NumberOfTargets"] > 1
    ].copy()

    branch_details = transitions.merge(
        branches[["SourceActivity"]],
        on="SourceActivity",
        how="inner"
    )

    branch_details["ShareOfTransitions"] = (
        branch_details["TransitionExecutions"]
        /
        branch_details["SourceActivity"].map(
            transitions.groupby("SourceActivity")[
                "TransitionExecutions"
            ].sum()
        )
        * 100
    ).round(2)

    print("\nАктивности с несколькими продолжениями:\n")

    if branches.empty:
        print("Развилки не обнаружены.")
    else:
        print(branches.to_string(index=False))

        print("\nВарианты продолжения:\n")

        print(
            branch_details[
                [
                    "SourceActivity",
                    "TargetActivity",
                    "TransitionExecutions",
                    "CasesCount",
                    "ShareOfTransitions"
                ]
            ].to_string(index=False)
        )

    # Сохраняем подробности развилок
    output_path = OUTPUT_DIR / "branch_analysis.csv"

    branch_details.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nФайл анализа развилок сохранён:")
    print(output_path)

    return branches, branch_details


def analyze_returns(df):
    """
    Определяет возвраты к ранее встречавшимся активностям.
    Повторные выполнения не удаляются.
    """

    print("\n" + "=" * 70)
    print("АНАЛИЗ ВОЗВРАТОВ И ПОВТОРНЫХ ВЫПОЛНЕНИЙ")
    print("=" * 70)

    return_records = []

    for process_id, group in df.sort_values(
        ["ProcessInstanceId", "EventIndex"]
    ).groupby("ProcessInstanceId", sort=False):

        activities = group["ActivityName"].tolist()

        seen = set()

        for index, activity in enumerate(activities):

            if activity in seen:

                return_records.append({
                    "ProcessInstanceId": process_id,
                    "EventIndex": index + 1,
                    "ActivityName": activity,
                    "PreviousActivity": activities[index - 1]
                })

            seen.add(activity)

    returns = pd.DataFrame(return_records)

    print("\nКоличество повторных выполнений:",
          len(returns))

    print(
        "Количество экземпляров с повторениями:",
        returns["ProcessInstanceId"].nunique()
        if not returns.empty else 0
    )

    if not returns.empty:

        print("\nПовторные активности:\n")

        print(
            returns["ActivityName"]
            .value_counts()
            .to_string()
        )

    output_path = OUTPUT_DIR / "return_analysis.csv"

    returns.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nФайл анализа повторений сохранён:")
    print(output_path)

    return returns
