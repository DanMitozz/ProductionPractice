from transition_analysis import (
    analyze_transitions,
    analyze_branches,
    analyze_returns
)

from variant_analysis import (
    analyze_variants,
    analyze_variants_by_outcome
)

from data_loader import (
    load_event_log,
    validate_event_log,
    print_data_summary
)

from activity_analysis import (
    analyze_activities,
    analyze_activity_results
)


def main():

    # Этап 1. Загрузка журнала
    df = load_event_log()

    # Этап 2. Проверка целостности
    is_valid = validate_event_log(df)

    # Этап 3. Общая статистика
    print_data_summary(df)

    if not is_valid:
        print("\nВНИМАНИЕ: журнал содержит замечания.")

    # Этап 4. Анализ активностей
    activity_statistics = analyze_activities(df)

    # Этап 5. Анализ результатов
    results_statistics = analyze_activity_results(df)

    print("\n" + "=" * 70)
    print("АНАЛИЗ ЗАВЕРШЁН")
    print("=" * 70)

    # Этап 6. Анализ переходов
    transitions = analyze_transitions(df)

    # Этап 7. Анализ развилок
    branches, branch_details = analyze_branches(
        transitions
    )

    # Этап 8. Анализ повторных выполнений
    returns = analyze_returns(df)

    # Этап 9. Анализ вариантов маршрутов
    variants = analyze_variants(df)

    # Этап 10. Анализ маршрутов по конечным исходам
    outcome_statistics = analyze_variants_by_outcome(
        variants
    )

if __name__ == "__main__":
    main()
