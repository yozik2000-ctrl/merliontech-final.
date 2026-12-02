from pathlib import Path
from datetime import datetime, timezone
import json5
import logging
import re
import sqlite3

import pandas as pd
from bs4 import BeautifulSoup


# ---------- PATHS AND SETTINGS ----------
BASE = Path(__file__).resolve().parent
SITES = BASE / "sites"
DB = BASE / "prices.db"
EXCEL = BASE / "normalized.xlsx"
LOG = BASE / "parser.log"

COLUMNS = [
    "source", "brand", "model", "category",
    "price", "old_price", "discount",
    "availability", "description",
]

logging.basicConfig(
    filename=LOG,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)


# ---------- HELPERS ----------
def read_html(filename: str) -> str:
    path = SITES / filename
    if not path.is_file():
        raise FileNotFoundError(f"Не найден файл источника: {path.name}")
    return path.read_text(encoding="utf-8")


def js_array(filename: str, marker: str, end: str):
    html = read_html(filename)
    marker_pos = html.index(marker)
    start = html.index("[", marker_pos)
    finish = html.index(end, start)
    return json5.loads(html[start:finish + 1])


def get_text(node, selector: str) -> str:
    item = node.select_one(selector)
    return item.get_text(" ", strip=True) if item else ""


def empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def pick(row, *keys):
    for key in keys:
        value = row.get(key)
        if not empty(value):
            return value
    return ""


def money(value):
    """Convert common price formats to a number; preserve missing values as empty."""
    if empty(value):
        return ""
    if isinstance(value, (int, float)):
        return value

    value = str(value).replace("\xa0", "").replace(" ", "")
    value = re.sub(r"[^\d,.-]", "", value)
    if not value:
        return ""

    if "," in value and "." in value:
        value = (
            value.replace(".", "").replace(",", ".")
            if value.rfind(",") > value.rfind(".")
            else value.replace(",", "")
        )
    elif "," in value:
        value = (
            value.replace(",", ".")
            if len(value.rsplit(",", 1)[1]) <= 2
            else value.replace(",", "")
        )
    elif "." in value and len(value.rsplit(".", 1)[1]) == 3:
        value = value.replace(".", "")

    try:
        number = float(value)
        return int(number) if number.is_integer() else number
    except ValueError:
        return ""


def percent(value):
    if empty(value):
        return ""
    if isinstance(value, (int, float)):
        return abs(value)
    match = re.search(r"\d+(?:[.,]\d+)?", str(value))
    return float(match.group().replace(",", ".")) if match else ""


# ---------- SOURCE PARSERS ----------
def parse_techno():
    return js_array("technomarket.html", "Ol=[", "];function jr")


def parse_byte_harbor():
    html = read_html("byte_harbor.html")
    start = html.index("const PRODUCTS = [")
    finish = html.index("];", start)
    block = html[start:finish]

    starts = list(re.finditer(r"\{\s*id:\s*['\"]unit-", block))
    products = []
    fields = [
        "manufacturer", "model", "shortTitle", "fullName", "type",
        "capacity", "price", "oldPrice", "discount", "briefDesc", "detailedDesc",
    ]

    for index, match in enumerate(starts):
        chunk_end = starts[index + 1].start() if index + 1 < len(starts) else len(block)
        chunk = block[match.start():chunk_end]
        product = {}
        for field in fields:
            value = re.search(rf"\b{field}\s*:\s*(['\"])(.*?)\1", chunk, re.S)
            if value:
                product[field] = value.group(2)
        products.append(product)

    if not products:
        raise ValueError("Byte Harbor: товары не найдены")
    return products


def parse_phone():
    soup = BeautifulSoup(read_html("phone.html"), "lxml")
    products = [{
        "model": get_text(card, ".card-title"),
        "brand": get_text(card, ".card-brand-meta"),
        "description": get_text(card, ".card-desc"),
        "price": get_text(card, ".card-price"),
        "category": "Смартфоны",
    } for card in soup.select(".phone-card")]
    if not products:
        raise ValueError("Phone: карточки .phone-card не найдены")
    return products


def parse_klava():
    return js_array("klava_shop.html", "const PRODUCTS = [", "];")


def parse_mouse():
    return js_array("mouse_store.html", "const PRODUCTS = [", "];")

def parse_dns():
    html = (BASE / "dns_product.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")

    def find(pattern):
        match = re.search(pattern, html, re.I)
        return match.group(1).strip() if match else ""

    heading = soup.select_one("h1")
    brand = find(r'data-brand="([^"]+)"')
    canonical = soup.select_one('link[rel="canonical"]')

    return [{
        "brand": brand.replace("Показать страницу производителя", "").strip(),
        "model": find(r"\[([A-Z0-9-]+)\]"),
        "name": heading.get_text(" ", strip=True) if heading else "",
        "category": "Внешние HDD",
        "price": "",
        "oldPrice": "",
        "availability": "",
        "description": "",
        "url": canonical.get("href") if canonical else "",
    }]


# ---------- NORMALIZATION ----------
def normalize(row, source):
    brand = pick(row, "brand", "manufacturer")
    if isinstance(brand, str):
        brand = brand.split(" • ", 1)[0]

    current_price = money(pick(row, "promoPrice", "price", "regularPrice"))
    old_price = money(pick(row, "oldPrice", "regularPrice"))
    discount = percent(pick(row, "discountPercent", "discount"))

    # Some prepared pages provide current and old prices but no explicit percent.
    # Derive it only when both values are numeric and the old price is higher.
    if empty(discount) and not empty(current_price) and not empty(old_price):
        if float(old_price) > float(current_price) > 0:
            discount = round((float(old_price) - float(current_price)) / float(old_price) * 100, 1)

    category = pick(row, "category", "type")
    if empty(category) and source == "Phone":
        category = "Смартфоны"

    return {
        "source": source,
        "brand": brand,
        "model": pick(row, "model", "shortName", "name", "fullName", "shortTitle"),
        "category": category,
        "price": current_price,
        "old_price": old_price,
        "discount": discount,
        "availability": pick(row, "availability", "stock", "inStock"),
        "description": pick(row, "description", "summary", "briefDesc", "detailedDesc"),
    }


# ---------- DATABASE ----------
def ensure_database():
    """Create both tables before parsing so even total source failure is logged."""
    with sqlite3.connect(DB) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                collected_at TEXT NOT NULL,
                source TEXT,
                brand TEXT,
                model TEXT,
                category TEXT,
                price REAL,
                old_price REAL,
                discount REAL,
                availability TEXT,
                description TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS run_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                collected_at TEXT NOT NULL,
                source TEXT,
                status TEXT,
                products INTEGER,
                error TEXT
            )
        """)


def save_database(data, timestamp):
    with sqlite3.connect(DB) as conn:
        conn.executemany("""
            INSERT INTO price_history (
                collected_at, source, brand, model, category,
                price, old_price, discount, availability, description
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            (
                timestamp,
                row["source"], row["brand"], row["model"], row["category"],
                row["price"] if not empty(row["price"]) else None,
                row["old_price"] if not empty(row["old_price"]) else None,
                row["discount"] if not empty(row["discount"]) else None,
                str(row["availability"]) if not empty(row["availability"]) else None,
                row["description"],
            )
            for row in data
        ])


def save_run_log(results, timestamp):
    with sqlite3.connect(DB) as conn:
        conn.executemany("""
            INSERT INTO run_log (collected_at, source, status, products, error)
            VALUES (?, ?, ?, ?, ?)
        """, [
            (timestamp, source, status, count, error)
            for source, status, count, error in results
        ])


# ---------- MAIN ----------
def main():
    ensure_database()
    run_timestamp = datetime.now(timezone.utc).isoformat()
    parsers = [
    ("TechnoMarket", parse_techno),
    ("Byte Harbor", parse_byte_harbor),
    ("Phone", parse_phone),
    ("Klava Shop", parse_klava),
    ("Mouse Store", parse_mouse),
    ("DNS", parse_dns),
]

    all_products = []
    results = []
    for source, parser in parsers:
        try:
            parsed = parser()
            if not parsed:
                raise ValueError("Источник вернул 0 товаров")
            normalized = [normalize(product, source) for product in parsed]
            all_products.extend(normalized)
            results.append((source, "OK", len(parsed), ""))
            logging.info("%s: собрано %s товаров", source, len(parsed))
        except Exception as error:
            results.append((source, "ERROR", 0, str(error)))
            logging.exception("%s: ошибка сбора", source)

    clean = pd.DataFrame(all_products, columns=COLUMNS)
    clean.to_excel(EXCEL, index=False)

    if all_products:
        save_database(all_products, run_timestamp)
    save_run_log(results, run_timestamp)

    print("\n========== РЕЗУЛЬТАТ СБОРА ==========")
    for source, status, count, error in results:
        print(f"{source}: {status} | {count} товаров")
        if error:
            print(f"  Ошибка: {error}")
    missing_prices = clean["price"].apply(empty).sum() if not clean.empty else 0
    print("------------------------------------")
    print(f"Всего товаров: {len(clean)}")
    print(f"Без цены: {missing_prices}")
    print(f"Успешных источников: {sum(status == 'OK' for _, status, _, _ in results)} из {len(parsers)}")
    print(f"Excel: {EXCEL.name} | SQLite: {DB.name} | Логи: {LOG.name}")

    if not all_products:
        raise RuntimeError("Не удалось собрать товары ни с одного источника")

    return clean


if __name__ == "__main__":
    main()
