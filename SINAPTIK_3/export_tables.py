import csv
import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"

def load(name):
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))

def row(group, numerator, denominator, unit, source):
    percent = f"{100 * numerator / denominator:.2f}".replace(".", ",") if denominator else ""
    return group, numerator, denominator, percent, unit, source

def write(name, rows):
    with (RESULTS / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["Показатель", "Количество", "База сравнения", "Доля, %",
                         "Единица учёта", "Исходные таблицы или архив"])
        writer.writerows(rows)

def main():
    server, checks, incidents = map(load, ["server", "checks", "incidents"])
    paths = server["orders"]["path"]
    buyers = sum(path["n"] for path in paths.values())
    labels = {"no_observed_trial": "Триал в истории отсутствует",
              "trial_after_purchase": "Триал после первой оплаты",
              "trial_before_or_at_purchase": "Триал к моменту первой оплаты"}
    write("01_purchase", [
        row(labels[key], paths[key]["n"], buyers, "покупатели", "users + orders")
        for key in labels
    ])
    fcm = next(token for token in checks["push_token"] if token["source"] == "fcm")
    write("02_repeat_trials", [
        row("Токены с двумя и более триальными аккаунтами", fcm["multi_trial_tokens"],
            fcm["trial_tokens"], "FCM-токены с триальным аккаунтом", "devices + users + orders"),
        row("Токены с тремя и более триальными аккаунтами", fcm["three_plus_trial_tokens"],
            fcm["trial_tokens"], "FCM-токены с триальным аккаунтом", "devices + users + orders"),
        row("Интервалы между соседними активациями от 60 до 84 часов", fcm["gaps_60_84"],
            fcm["gaps"], "интервалы между активациями на одном токене", "devices + users + orders"),
        row("Токены хотя бы с одним интервалом 60–84 часа", fcm["tokens_with_60_to_84h_gap"],
            fcm["multi_trial_tokens"], "FCM-токены с несколькими триальными аккаунтами",
            "devices + users + orders")
    ])
    write("03_ads", [
        row(f"Дни с рекламой при числе бесплатных подключений {frequency}", data["ad_days"],
            data["days"], "пары аккаунт — день, 2–28 сентября 2026",
            "user_connection_logs_09_26 + adv_view_history")
        for frequency, data in server["ads"]["by_connection_count"].items()
    ])
    attempts = incidents["connection_attempts"]
    outcomes = {"success": "Переход в подключённое состояние",
                "failed": "Возврат в отключённое состояние",
                "interrupted": "Переход в состояние отключения"}
    write("04_incidents", [
        row(f"Ошибка загрузки конфигурации: {label}", attempts[key].get("config_error", 0),
            attempts[key]["total"], "попытки с этим исходом в пределах 60 секунд", "logs.zip")
        for key, label in outcomes.items()
    ] + [
        row("Нет конечного перехода в том же файле за 60 секунд", attempts["no_terminal"]["total"],
            sum(data["total"] for data in attempts.values()), "попытки", "logs.zip")
    ])

if __name__ == "__main__":
    main()
