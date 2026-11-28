"""Offline parsers for product lists and pasted chats (no AI, no database)."""
import unittest
from unittest.mock import patch

import importers
import llm


class ProductListTests(unittest.TestCase):
    def rows(self, text):
        return [(r["name"], r["price"], r["stock"], r["stock_guessed"]) for r in importers.parse_product_text(text)]

    def test_typed_lines_keep_numbers_that_belong_to_the_name(self):
        self.assertEqual(self.rows("Lawn suit 3 piece - Rs 2500 - 10 pcs\nKhussa - 1800 - 4\nDupatta, 900, 2"),
                         [("Lawn suit 3 piece", 2500, 10, False), ("Khussa", 1800, 4, False), ("Dupatta", 900, 2, False)])
        self.assertEqual(self.rows("Lawn suit 3 piece 2500"), [("Lawn suit 3 piece", 2500, 10, True)])
        self.assertEqual(self.rows("Shoes size 42 Rs. 3500 stock 6"), [("Shoes size 42", 3500, 6, False)])
        self.assertEqual(self.rows("Kurti: 1,250 Rs (12 pcs)"), [("Kurti", 1250, 12, False)])

    def test_urdu_lines_and_urdu_digits(self):
        rows = importers.parse_product_text("کرتا ۱۵۰۰ روپے ۵ عدد")
        self.assertEqual((rows[0]["name"], rows[0]["name_ur"], rows[0]["price"], rows[0]["stock"]),
                         ("کرتا", "کرتا", 1500, 5))

    def test_sheet_and_csv_with_header(self):
        self.assertEqual(self.rows("name\tprice\tstock\nKurta\t1200\t5"), [("Kurta", 1200, 5, False)])
        self.assertEqual(self.rows("Name,Price,Stock\nCap,800,20"), [("Cap", 800, 20, False)])

    def test_missing_price_is_flagged_for_review(self):
        row = importers.parse_product_text("Tote bag")[0]
        self.assertTrue(row["needs_review"])
        self.assertIsNone(row["price"])


PRODUCTS = [
    {"id": "p-khussa", "name": "کھسہ", "name_ur": "کھسہ"},
    {"id": "p-kurti", "name": "Kurti", "name_ur": None},
    {"id": "p-lawn", "name": "لان سوٹ تھری پیس", "name_ur": "لان سوٹ تھری پیس"},
    {"id": "p-dupatta", "name": "Dupatta chiffon", "name_ur": None},
]


class ChatDraftTests(unittest.TestCase):
    def test_roman_urdu_chat_matches_urdu_named_products(self):
        draft = importers.parse_chat(
            "[29/11/26, 8:10 PM] Customer: Salam, 2 kurti chahiye aur 1 khussa\n"
            "[29/11/26, 8:11 PM] Shop: Ji zaroor. Naam aur address?\n"
            "[29/11/26, 8:12 PM] Customer: Naam: Hina Tariq\n"
            "[29/11/26, 8:12 PM] Customer: House 44, Street 2, Model Town, Lahore\n"
            "[29/11/26, 8:13 PM] Customer: 0333-5550303", PRODUCTS)
        self.assertEqual(draft["items"], [{"product_id": "p-kurti", "qty": 2}, {"product_id": "p-khussa", "qty": 1}])
        self.assertEqual((draft["customer_name"], draft["phone"], draft["address"]),
                         ("Hina Tariq", "+923335550303", "House 44, Street 2, Model Town, Lahore"))
        self.assertEqual(draft["missing"], [])
        self.assertFalse(draft["used_ai"])

    def test_names_and_addresses_inside_sentences(self):
        draft = importers.parse_chat(
            "[29/11/26, 8:10 PM] +92 321 5550199: AoA, mujhe do kurtiyan chahiye aur ek khussa size 38\n"
            "[29/11/26, 8:11 PM] Shop: Ji zaroor, apna naam aur pura pata bhej dein\n"
            "[29/11/26, 8:12 PM] +92 321 5550199: Mera naam Sadia Iqbal hai. Ghar no 14 gali 3 mohalla Islampura, Sialkot\n",
            PRODUCTS)
        self.assertEqual((draft["customer_name"], draft["phone"], draft["address"]),
                         ("Sadia Iqbal", "+923215550199", "Ghar no 14 gali 3 mohalla Islampura, Sialkot"))
        self.assertEqual(draft["items"], [{"product_id": "p-kurti", "qty": 2}, {"product_id": "p-khussa", "qty": 1}])

    def test_one_word_of_a_long_name_is_not_enough(self):
        draft = importers.parse_chat("Suit kitne ka hai? 3 dupatta chahiye", PRODUCTS)
        self.assertEqual(draft["items"], [{"product_id": "p-dupatta", "qty": 3}])
        self.assertEqual(set(draft["missing"]), {"customer_name", "phone", "address"})

    def test_ai_cannot_invent_a_phone_or_a_product(self):
        fake = {"customer_name": "Bilal", "phone": "0300 9999999", "address": "House 1, Gulberg, Lahore",
                "items": [{"product_name": "iPhone", "qty": 1}, {"product_name": "kurti", "qty": 2}]}
        with patch("importers.ai_enabled", return_value=True), patch.object(llm, "generate_json", return_value=fake):
            draft = importers.parse_chat("Bilal here, 2 kurti please, call 0321 5550101", PRODUCTS)
        self.assertEqual(draft["phone"], "+923215550101")  # the AI's number was not in the chat
        self.assertEqual(draft["items"], [{"product_id": "p-kurti", "qty": 2}])
        self.assertTrue(draft["used_ai"])

    def test_ai_outage_falls_back_to_rules(self):
        with patch("importers.ai_enabled", return_value=True), \
                patch.object(llm, "generate_json", side_effect=llm.AIUnavailable("http_503")):
            draft = importers.parse_chat("2 kurti, 0321 5550101", PRODUCTS)
        self.assertEqual(draft["items"], [{"product_id": "p-kurti", "qty": 2}])
        self.assertFalse(draft["used_ai"])


class GeminiNativeTests(unittest.TestCase):
    def test_overloaded_model_falls_back_once(self):
        calls = []

        def fake_once(model, *args):
            calls.append(model)
            raise llm.AIUnavailable("http_503")
        with patch("llm.ai_enabled", create=True), patch("config.ai_enabled", return_value=True),                 patch.object(llm, "_generate_once", side_effect=fake_once):
            with self.assertRaises(llm.AIUnavailable):
                llm.generate_json("prompt", model="gemini-x")
        self.assertEqual(calls, ["gemini-x", llm.FALLBACK_MODEL])

    def test_bad_request_is_not_retried(self):
        with patch("config.ai_enabled", return_value=True),                 patch.object(llm, "_generate_once", side_effect=llm.AIUnavailable("http_400")) as once:
            with self.assertRaises(llm.AIUnavailable):
                llm.generate_json("prompt")
        self.assertEqual(once.call_count, 1)

    def test_ai_off_raises_without_a_request(self):
        with patch("llm.httpx.Client") as client:
            with self.assertRaises(llm.AIUnavailable):
                llm.generate_json("prompt")
        client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
