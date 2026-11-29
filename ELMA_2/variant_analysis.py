
from pathlib import Path
from collections import defaultdict

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"


def analyze_variants(df):
    """
    Выделяет уникальные полные последовательности
    активностей и рассчитывает частоту каждого маршрута.
    """

    OUTPUT_DIR.mkdir(exist_ok=True)

    print("\n" + "=" * 70)
    print("АНАЛИЗ ВАРИАНТОВ МАРШРУТОВ")
    print("=" * 70)

    # Сортировка по экземпляру и числовому EventIndex
    df = df.sort_values(
        ["ProcessInstanceId", "EventIndex"]
    )

    # Собираем полные последовательности
    route_cases = defaultdict(list)

    for process_id, group in df.groupby(
        "ProcessInstanceId",
        sort=False
    ):

        route = tuple(group["ActivityName"].tolist())

        route_cases[route].append(process_id)

    total_cases = df["ProcessInstanceId"].nunique()

    records = []

    # Сортировка вариантов по частоте
    sorted_routes = sorted(
        route_cases.items(),
        key=lambda item: (-len(item[1]), item[0])
    )

    for number, (route, process_ids) in enumerate(
        sorted_routes,
        start=1
    ):

        number_of_cases = len(process_ids)

        share = number_of_cases / total_cases

        records.append({
            "Variant": f"V{number:03d}",
            "Route": " -> ".join(route),
            "NumberOfCases": number_of_cases,
            "Share": round(share, 2),
            "NumberOfEvents": len(route),
            "TerminalOutcome": route[-1],
            "ExampleProcessInstanceId": process_ids[0]
        })

    result = pd.DataFrame(records)

    # Проверяем, что все экземпляры учтены
    accounted_cases = result["NumberOfCases"].sum()

    if accounted_cases != total_cases:
        raise ValueError(
            "Количество заявок в вариантах "
            "не совпадает с количеством экземпляров"
        )

    # Обязательный CSV по шаблону задания
    template_result = result[
        ["Variant", "Route", "NumberOfCases", "Share"]
    ]

    template_path = OUTPUT_DIR / "variants.csv"

    template_result.to_csv(
        template_path,
        index=False,
        encoding="utf-8-sig"
    )

    # Дополнительная подробная таблица
    details_path = OUTPUT_DIR / "variant_details.csv"

    result.to_csv(
        details_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nВсего экземпляров:", total_cases)

    print("Количество уникальных маршрутов:", len(result))

    print(
        "\nКоличество заявок по всем вариантам:",
        accounted_cases
    )

    print("\nДОЛИ ВАРИАНТОВ МАРШРУТОВ:\n")

    print(
        template_result.to_string(index=False)
    )

    # Анализ наиболее распространённых маршрутов
    print("\n" + "=" * 70)
    print("НАИБОЛЕЕ РАСПРОСТРАНЁННЫЕ МАРШРУТЫ")
    print("=" * 70)

    print(
        template_result.head(10).to_string(index=False)
    )

    # Анализ редких маршрутов
    print("\n" + "=" * 70)
    print("РЕДКИЕ МАРШРУТЫ (ОДИН ЭКЗЕМПЛЯР)")
    print("=" * 70)

    rare_routes = template_result[
        template_result["NumberOfCases"] == 1
    ]

    print("Количество редких маршрутов:", len(rare_routes))

    if not rare_routes.empty:
        print(rare_routes.to_string(index=False))

    print("\nФайл вариантов по шаблону:")
    print(template_path)

    print("\nПодробная таблица:")
    print(details_path)

    return result


def analyze_variants_by_outcome(variants):
    """
    Сравнивает количество и распространённость
    маршрутов по конечным исходам процесса.
    """

    print("\n" + "=" * 70)
    print("АНАЛИЗ ВАРИАНТОВ ПО КОНЕЧНЫМ ИСХОДАМ")
    print("=" * 70)

    outcome_statistics = (
        variants
        .groupby("TerminalOutcome")
        .agg(
            NumberOfVariants=("Variant", "count"),
            NumberOfCases=("NumberOfCases", "sum")
        )
        .reset_index()
    )

    total_cases = variants["NumberOfCases"].sum()

    outcome_statistics["CasesShare"] = (
        outcome_statistics["NumberOfCases"]
        / total_cases * 100
    ).round(2)

    print(
        outcome_statistics.to_string(index=False)
    )

    output_path = OUTPUT_DIR / "outcome_statistics.csv"

    outcome_statistics.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nСтатистика конечных исходов сохранена:")
    print(output_path)

    return outcome_statistics
