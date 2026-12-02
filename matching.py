
from pathlib import Path
from difflib import SequenceMatcher
import re
import pandas as pd

BASE = Path(__file__).resolve().parent
INPUT = BASE / "normalized.xlsx"
OUTPUT = BASE / "matches.xlsx"

TARGETS = [
    (1, "Ноутбуки", "ASUS", "E1504TA-BQ403"),
    (2, "Ноутбуки", "Huawei", "MCLG-X"),
    (3, "Ноутбуки", "Acer", "AG14-I71M-53GM"),
    (4, "Смартфоны", "Apple", "iPhone 18 Pro 1Tb"),
    (5, "Смартфоны", "Samsung", "Galaxy S26 Ultra 12/256Gb"),
    (6, "Смартфоны", "TECNO", "Camon 50 12/256Gb"),
    (7, "Внешние накопители", "Toshiba", "HDTB510EK3AA"),
    (8, "Внешние накопители", "Seagate", "STKM5000400"),
    (9, "Компьютерные мыши", "Logitech", "M240 Silent"),
    (10, "Компьютерные мыши", "Genius", "NX-9000BT V2"),
    (11, "Компьютерные мыши", "HYPERX", "Pulsefire Fuse"),
    (12, "Клавиатуры", "NuPhy", "AIR75-TW1-F"),
    (13, "Клавиатуры", "A4TECH Bloody", "MS98 PLUS"),
    (14, "Клавиатуры", "A4TECH Bloody", "S98 Naraka"),
]

ALLOWED = {
    "Ноутбуки": {
        "TechnoMarket": ["business", "home", "study", "work"]
    },
    "Смартфоны": {"Phone": ["смартфоны"]},
    "Внешние накопители": {
        "Byte Harbor": ["hdd"],
        "DNS": ["внешние hdd"]
    },
    "Компьютерные мыши": {"Mouse Store": ["mouse"]},
    "Клавиатуры": {"Klava Shop": ["клавиатуры"]},
}


def norm(value):
    if pd.isna(value):
        return ""
    return re.sub(r"[^a-zа-я0-9]", "", str(value).lower())


def same_brand(found, expected):
    return bool(norm(found) and norm(expected) and norm(found) == norm(expected))

def model_matches(found, target):
    tokens = re.findall(r"[a-zа-яё0-9]+", str(target).lower())

    if not tokens:
        return False

    pattern = (
        r"(?<![a-zа-яё0-9])"
        + r"[\W_]*".join(re.escape(token) for token in tokens)
        + r"(?![a-zа-яё0-9])"
    )

    return bool(re.search(pattern, str(found), re.IGNORECASE))
def match_source(store, category, brand, model):
    allowed = ALLOWED.get(category, {}).get(store, [])
    if not allowed:
        return None, 0, "Источник не относится к категории"

    candidates = catalog[
        (catalog["source"] == store)
        & catalog["category"].apply(lambda x: norm(x) in [norm(v) for v in allowed])
        & catalog["brand"].apply(lambda x: same_brand(x, brand))
    ]

    if candidates.empty:
        return None, 0, "Товар по бренду и категории не найден"

    target = norm(model)
    scored = []

    for _, item in candidates.iterrows():
        found = norm(item["model"])
        if not found:
            continue

        score = SequenceMatcher(None, target, found).ratio()
        if model_matches(item["model"], model):
            return item, 1.0, "Точное совпадение модели с проверкой границ"   

        scored.append((score, item))

    if not scored:
        return None, 0, "Модель отсутствует"

    score, item = max(scored, key=lambda x: x[0])

    if score >= 0.65:
        return item, score, "Похожая модель — нужна ручная проверка"

    return None, score, "Точное совпадение не найдено"

def validate_result(result):
    expected_ids = {item[0] for item in TARGETS}
    actual_ids = set(result["ID"].dropna().astype(int))

    if actual_ids != expected_ids:
        raise ValueError("Не все товары тестового набора обработаны")

    allowed_statuses = {"matched", "review", "not_found"}
    if not set(result["Статус"]).issubset(allowed_statuses):
        raise ValueError("Обнаружен неизвестный статус")

    if result.duplicated(["ID", "Источник"]).any():
        raise ValueError("Обнаружены дубли проверок")

    scores = pd.to_numeric(result["Сходство"], errors="coerce")
    if scores.isna().any() or not scores.between(0, 1).all():
        raise ValueError("Некорректные значения сходства")

    matched = result[result["Статус"] == "matched"]

    if matched["Найденная модель"].fillna("").str.strip().eq("").any():
        raise ValueError("Подтверждено совпадение без модели")

    if (matched["Сходство"] != 1.0).any():
        raise ValueError("Точное совпадение имеет неверный рейтинг")



    print("Контроль качества: ПРОЙДЕН")
def main():
    global catalog

    if not INPUT.exists():
        raise FileNotFoundError("Сначала выполни python main.py")

    catalog = pd.read_excel(INPUT)

    required = {
        "source", "category", "brand", "model",
        "price", "old_price", "discount"
    }
    missing = required - set(catalog.columns)
    if missing:
        raise ValueError(f"Нет столбцов: {', '.join(sorted(missing))}")

    rows = []

    for number, category, brand, model in TARGETS:
        for store in ALLOWED[category]:
            item, score, reason = match_source(store, category, brand, model)

            status = (
                "matched" if item is not None and score == 1
                else "review" if item is not None
                else "not_found"
            )

            rows.append({
                "ID": number,
                "Категория": category,
                "Бренд": brand,
                "Модель тестового набора": model,
                "Источник": store,
                "Найденная модель": item["model"] if item is not None else "",
                "Цена": item["price"] if item is not None else None,
                "Старая цена": item["old_price"] if item is not None else None,
                "Скидка": item["discount"] if item is not None else None,
                "Статус": status,
                "Сходство": round(score, 3),
                "Причина": reason,
            })

    result = pd.DataFrame(rows)

    validate_result(result)

    result.to_excel(OUTPUT, index=False)

    print("\n========== MATCHING ==========")
    print(result["Статус"].value_counts().to_string())
    print("------------------------------")
    print(f"Проверок: {len(result)}")
    print(f"Товаров в тестовом наборе: {len(TARGETS)}")
    print(f"Отчёт: {OUTPUT.name}")


if __name__ == "__main__":
    main()
