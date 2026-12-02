from io import BytesIO
from pathlib import Path
import sqlite3

import pandas as pd
import plotly.express as px
import streamlit as st


BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "prices.db"
PRODUCTS_PATH = BASE / "normalized.xlsx"
MATCHES_PATH = BASE / "matches.xlsx"

st.set_page_config(
    page_title="MerlionTech Analytics",
    page_icon="📊",
    layout="wide"
)

st.title("📊 MerlionTech Analytics")
st.caption("Анализ цен, скидок и конкурентов — 6 источников")

if not PRODUCTS_PATH.exists():
    st.error("Нет normalized.xlsx. Сначала выполни python main.py")
    st.stop()

products = pd.read_excel(PRODUCTS_PATH)

for column in [
    "source", "brand", "model", "category",
    "price", "old_price", "discount",
    "availability", "description"
]:
    if column not in products.columns:
        products[column] = pd.NA

for column in ["price", "old_price", "discount"]:
    products[column] = pd.to_numeric(
        products[column], errors="coerce"
    )

history = pd.DataFrame()
run_log = pd.DataFrame()

if DB_PATH.exists():
    with sqlite3.connect(DB_PATH) as connection:
        try:
            history = pd.read_sql_query(
                "SELECT * FROM price_history", connection
            )
        except sqlite3.Error as error:
            st.warning(f"Ошибка истории цен: {error}")

        try:
            run_log = pd.read_sql_query(
                "SELECT * FROM run_log", connection
            )
        except sqlite3.Error as error:
            st.warning(f"Ошибка журнала запусков: {error}")


# 1. СОСТОЯНИЕ ИСТОЧНИКОВ
st.header("🟢 Состояние сбора данных")

if not run_log.empty:
    if "collected_at" in run_log.columns:
        run_log["collected_at"] = pd.to_datetime(
            run_log["collected_at"], errors="coerce"
        )
        latest_runs = (
            run_log.sort_values("collected_at")
            .groupby("source", as_index=False)
            .tail(1)
            .sort_values("source")
        )
    else:
        latest_runs = run_log

    columns = [
        c for c in [
            "source", "collected_at", "status", "products", "error"
        ] if c in latest_runs.columns
    ]

    st.dataframe(
        latest_runs[columns],
        width="stretch",
        hide_index=True
    )

    if "status" in latest_runs.columns:
        if (latest_runs["status"] != "OK").any():
            st.warning("Есть источники с ошибками.")
        else:
            st.success("Все последние запуски источников успешны.")
else:
    st.info("Журнал запусков пока пуст.")

st.divider()


# 2. ОСНОВНЫЕ KPI
st.header("📌 Основные показатели")

k1, k2, k3, k4 = st.columns(4)

mean_price = products["price"].mean()

k1.metric("Товарных записей", len(products))
k2.metric("Источников", products["source"].nunique())
k3.metric(
    "Средняя цена",
    f"{mean_price:,.0f} ₽" if pd.notna(mean_price) else "Нет данных"
)
k4.metric("Снимков истории", len(history))

st.divider()


# 3. КОЛИЧЕСТВО ТОВАРОВ ПО МАГАЗИНАМ
st.header("🏬 Товары по магазинам")

shop_counts = (
    products.groupby("source")
    .size()
    .reset_index(name="Количество товаров")
)

if not shop_counts.empty:
    fig = px.bar(
        shop_counts,
        x="source",
        y="Количество товаров",
        color="source",
        text="Количество товаров",
        labels={
            "source": "Магазин",
            "Количество товаров": "Количество"
        }
    )
    st.plotly_chart(fig, width="stretch")

st.divider()


# 4. СКИДКИ И ПРОМО
st.header("🏷️ Скидки и промо")

discounts = products.dropna(subset=["discount"]).copy()
discounts = discounts[discounts["discount"] > 0]

if not discounts.empty:
    c1, c2 = st.columns(2)
    c1.metric("Товаров со скидкой", len(discounts))
    c2.metric(
        "Средняя скидка",
        f"{discounts['discount'].mean():.1f}%"
    )

    fig = px.bar(
        discounts,
        x="model",
        y="discount",
        color="source",
        labels={
            "model": "Товар",
            "discount": "Скидка, %"
        }
    )
    st.plotly_chart(fig, width="stretch")

    st.dataframe(
        discounts[
            ["source", "brand", "model", "price", "old_price", "discount"]
        ],
        width="stretch",
        hide_index=True
    )
else:
    st.info("В текущей выгрузке скидки не обнаружены.")

st.divider()


# 5. АНАЛИЗ ЦЕН
st.header("💰 Анализ цен")

priced = products.dropna(subset=["price"]).copy()

if not priced.empty:
    c1, c2 = st.columns(2)

    with c1:
        st.subheader("🔽 Самые дешёвые")
        st.dataframe(
            priced.nsmallest(5, "price")[
                ["brand", "model", "source", "price"]
            ],
            width="stretch",
            hide_index=True
        )

    with c2:
        st.subheader("🔼 Самые дорогие")
        st.dataframe(
            priced.nlargest(5, "price")[
                ["brand", "model", "source", "price"]
            ],
            width="stretch",
            hide_index=True
        )

category_prices = (
    products.dropna(subset=["category", "price"])
    .groupby("category", as_index=False)["price"]
    .mean()
    .sort_values("price", ascending=False)
)

if not category_prices.empty:
    st.subheader("Средняя цена по категориям")

    fig = px.bar(
        category_prices,
        x="category",
        y="price",
        text_auto=".0f",
        labels={
            "category": "Категория",
            "price": "Средняя цена, ₽"
        }
    )
    st.plotly_chart(fig, width="stretch")

st.divider()


# 6. ИСТОРИЯ ЦЕН
st.header("📈 История изменения цен")

if not history.empty:
    required = {
        "collected_at", "brand", "model", "source", "price"
    }

    if required.issubset(history.columns):
        history["collected_at"] = pd.to_datetime(
            history["collected_at"], errors="coerce"
        )
        history["price"] = pd.to_numeric(
            history["price"], errors="coerce"
        )

        history["product"] = (
            history["brand"].fillna("").astype(str)
            + " "
            + history["model"].fillna("").astype(str)
        ).str.strip()

        options = sorted(
            history.loc[
                history["price"].notna(), "product"
            ].unique()
        )

        if options:
            selected_product = st.selectbox(
                "Выбери товар для анализа истории",
                options
            )

            selected_history = history[
                (history["product"] == selected_product)
                & history["price"].notna()
            ].sort_values("collected_at")

            fig = px.line(
                selected_history,
                x="collected_at",
                y="price",
                color="source",
                markers=True,
                title=f"История цен: {selected_product}",
                labels={
                    "collected_at": "Дата",
                    "price": "Цена, ₽",
                    "source": "Магазин"
                }
            )

            st.plotly_chart(fig, width="stretch")

            st.dataframe(
                selected_history[
                    [
                        "collected_at", "source", "price",
                        "old_price", "discount"
                    ]
                ],
                width="stretch",
                hide_index=True
            )
        else:
            st.info("В истории пока нет числовых цен.")
    else:
        st.warning("Структура таблицы истории отличается от ожидаемой.")
else:
    st.info("История пока пуста. Запусти python main.py повторно.")

st.divider()


# 7. СОПОСТАВЛЕНИЕ ТОВАРОВ
st.header("🔍 Сопоставление тестовых товаров")

if MATCHES_PATH.exists():
    matches = pd.read_excel(MATCHES_PATH)

    required = {
        "ID", "Категория", "Бренд",
        "Модель тестового набора", "Источник",
        "Найденная модель", "Цена", "Старая цена",
        "Скидка", "Статус", "Сходство", "Причина"
    }

    missing = required - set(matches.columns)

    if missing:
        st.error(f"Нет столбцов: {sorted(missing)}")
    else:
        found = matches[matches["Статус"] == "matched"]
        review = matches[matches["Статус"] == "review"]

        total_ids = matches["ID"].nunique()
        found_ids = found["ID"].nunique()
        coverage = found_ids / total_ids * 100 if total_ids else 0

        c1, c2, c3, c4 = st.columns(4)

        c1.metric("Тестовых SKU", total_ids)
        c2.metric("Найдено SKU", found_ids)
        c3.metric("Покрытие", f"{coverage:.0f}%")
        c4.metric("Совпадений", len(found))

        st.caption(
            f"Проверок: {len(matches)} | "
            f"Ручная проверка: {len(review)} | "
            f"Не найдено: {(matches['Статус'] == 'not_found').sum()}"
        )

        st.dataframe(
            matches,
            width="stretch",
            hide_index=True
        )

        if not found.empty:
            ids = sorted(found["ID"].dropna().astype(int).unique())

            labels = {
                int(row["ID"]):
                f"{row['Бренд']} — {row['Модель тестового набора']}"
                for _, row in found.drop_duplicates("ID").iterrows()
            }

            selected_id = st.selectbox(
                "Выбери тестовый товар",
                ids,
                format_func=lambda value: labels[value]
            )

            selected_rows = matches[matches["ID"] == selected_id]

            st.dataframe(
                selected_rows[
                    [
                        "Источник", "Найденная модель", "Цена",
                        "Старая цена", "Скидка", "Статус",
                        "Сходство", "Причина"
                    ]
                ],
                width="stretch",
                hide_index=True
            )

else:
    st.warning("Нет matches.xlsx. Выполни python matching.py")

st.divider()


# 8. КАТАЛОГ И ЭКСПОРТ
st.header("🛒 Каталог товаров")

filtered = products.copy()

c1, c2, c3 = st.columns(3)

with c1:
    shop_filter = st.selectbox(
        "Магазин",
        ["Все магазины"] + sorted(
            products["source"].dropna().astype(str).unique()
        )
    )

with c2:
    brand_filter = st.selectbox(
        "Бренд",
        ["Все бренды"] + sorted(
            products["brand"].dropna().astype(str).unique()
        )
    )

with c3:
    category_filter = st.selectbox(
        "Категория",
        ["Все категории"] + sorted(
            products["category"].dropna().astype(str).unique()
        )
    )

query = st.text_input(
    "🔎 Поиск товара",
    placeholder="Например, Logitech M240 или iPhone"
)

if shop_filter != "Все магазины":
    filtered = filtered[filtered["source"] == shop_filter]

if brand_filter != "Все бренды":
    filtered = filtered[filtered["brand"].astype(str) == brand_filter]

if category_filter != "Все категории":
    filtered = filtered[filtered["category"].astype(str) == category_filter]

if query:
    mask = (
        filtered["model"].fillna("").astype(str).str.contains(
            query, case=False, regex=False
        )
        | filtered["brand"].fillna("").astype(str).str.contains(
            query, case=False, regex=False
        )
    )
    filtered = filtered[mask]

st.caption(f"Найдено записей: {len(filtered)} из {len(products)}")

st.dataframe(
    filtered,
    width="stretch",
    hide_index=True
)

buffer = BytesIO()

with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
    filtered.to_excel(
        writer,
        index=False,
        sheet_name="Товары"
    )

st.download_button(
    "📥 Скачать каталог в Excel",
    data=buffer.getvalue(),
    file_name="merliontech_catalog.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)