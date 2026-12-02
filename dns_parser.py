
from pathlib import Path
from bs4 import BeautifulSoup
import re


def parse_dns(file="dns_product.html"):
    html = Path(file).read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")

    def find(pattern):
        m = re.search(pattern, html, re.I)
        return m.group(1).strip() if m else None

    title = soup.select_one("h1")
    brand = find(r'data-brand="([^"]+)"')
    reviews = soup.select_one(".product-card-top__rating")
    reviews_match = re.search(r"(\d+)\s*отзыв", reviews.get_text(" ", strip=True)) if reviews else None
    url = soup.select_one('link[rel="canonical"]')

    return {
        "source": "DNS",
        "name": title.get_text(" ", strip=True) if title else (soup.title.get_text(" ", strip=True) if soup.title else None),
        "brand": brand.replace("Показать страницу производителя", "").strip() if brand else None,
        "model": find(r"\[([A-Z0-9-]+)\]"),
        "product_code": find(r"Код товара:?\s*</[^>]+>\s*(\d+)"),
        "price": None,
        "rating": None,
        "reviews": int(reviews_match.group(1)) if reviews_match else None,
        "url": url.get("href") if url else None
    }


if __name__ == "__main__":
    print(parse_dns())
