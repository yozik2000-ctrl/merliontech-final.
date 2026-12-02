import unittest
import pandas as pd
import matching


class MatchingTests(unittest.TestCase):

    def test_exact_brand(self):
        self.assertTrue(
            matching.same_brand("A4TECH Bloody", "A4TECH Bloody")
        )

    def test_wrong_brand(self):
        self.assertFalse(
            matching.same_brand("A4TECH", "A4TECH Bloody")
        )

    def test_exact_model(self):
        self.assertTrue(
            matching.model_matches("MateBook MCLG-X, 2024", "MCLG-X")
        )

    def test_model_suffix_rejected(self):
        self.assertFalse(
            matching.model_matches("MateBook MCLG-X2", "MCLG-X")
        )

    def test_model_extra_letter_rejected(self):
        self.assertFalse(
            matching.model_matches(
                "Vivobook E1504TA-BQ403A", "E1504TA-BQ403"
            )
        )

    def test_wrong_category_rejected(self):
        matching.catalog = pd.DataFrame([{
            "source": "DNS",
            "category": "Внешние HDD",
            "brand": "Toshiba",
            "model": "HDTB510EK3AA",
            "price": 8490,
            "old_price": None,
            "discount": None
        }])

        item, score, reason = matching.match_source(
            "DNS", "Ноутбуки", "Toshiba", "HDTB510EK3AA"
        )
        self.assertIsNone(item)

    def test_similar_model_requires_review(self):
        matching.catalog = pd.DataFrame([{
            "source": "TechnoMarket",
            "category": "business",
            "brand": "ASUS",
            "model": "E1504TA-BQ403A",
            "price": 34990,
            "old_price": None,
            "discount": None
        }])

        item, score, reason = matching.match_source(
            "TechnoMarket", "Ноутбуки", "ASUS",
            "E1504TA-BQ403"
        )

        self.assertIsNotNone(item)
        self.assertLess(score, 1.0)
        self.assertIn("ручная проверка", reason)

    def make_valid_result(self):
        return pd.DataFrame([
            {
                "ID": number,
                "Источник": f"Source {number}",
                "Статус": "matched",
                "Сходство": 1.0,
                "Найденная модель": model
            }
            for number, category, brand, model in matching.TARGETS
        ])

    def test_validate_accepts_valid_result(self):
        matching.validate_result(self.make_valid_result())

    def test_validate_rejects_bad_similarity(self):
        result = self.make_valid_result()
        result.loc[0, "Сходство"] = 1.5

        with self.assertRaises(ValueError):
            matching.validate_result(result)

    def test_validate_rejects_duplicates(self):
        result = self.make_valid_result()
        result = pd.concat(
            [result, result.iloc[[0]]],
            ignore_index=True
        )

        with self.assertRaises(ValueError):
            matching.validate_result(result)

    def test_validate_accepts_unmatched_product(self):
        result = self.make_valid_result()
        result.loc[0, "Статус"] = "not_found"

        matching.validate_result(result)


if __name__ == "__main__":
    unittest.main(verbosity=2)