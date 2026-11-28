import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

import handlers
import llm


SELLER_ID = uuid4()
CONVERSATION_ID = uuid4()
CUSTOMER_ID = uuid4()
PRODUCT_ID = uuid4()


class FakeCursor:
    # Set up this test double's initial state.
    def __init__(self, stock=10, latest_order=None):
        self.stock = stock
        self.latest_order = latest_order
        self.result = None
        self.rows = []
        self.executed = []
        self.history = []
        self.state = {}

    # Record the query and prepare a mocked database result.
    def execute(self, query, params=None):
        normalized = " ".join(query.lower().split())
        self.executed.append((normalized, params))
        if normalized.startswith("select name from sellers"):
            self.result = ("Test Shop",)
        elif normalized.startswith("select id,name,name_ur,price,stock from products"):
            self.rows = [(PRODUCT_ID, "Cotton Shirt", "کاٹن شرٹ", 1500, self.stock)]
        elif normalized.startswith("select status,created_at from orders"):
            self.result = self.latest_order
        elif normalized.startswith("select count(*) from messages"):
            self.result = (1,)
        elif normalized.startswith("select direction,body from messages"):
            self.rows = self.history
        elif normalized.startswith("select name,name_ur,price,stock from products"):
            self.result = ("Cotton Shirt", "کاٹن شرٹ", 1500, self.stock)
        elif normalized.startswith("select customer_id from conversations"):
            self.result = (CUSTOMER_ID,)
        elif normalized.startswith("select state from conversations"):
            self.result = (dict(self.state),)
        elif normalized.startswith("update conversations set state=%s::jsonb"):
            # The proposal awaiting a yes is remembered between messages.
            self.state = params[0].adapted
        else:
            self.result = None

    # Return and clear the next mocked database row.
    def fetchone(self):
        result, self.result = self.result, None
        return result

    # Return and clear the mocked database rows.
    def fetchall(self):
        result, self.rows = self.rows, []
        return result

    # Return the parameters of every query that starts with this text.
    def params_for(self, prefix):
        return [params for query, params in self.executed if query.startswith(prefix)]


# Build a minimal customer message event for the test.
def make_event(text):
    return SimpleNamespace(text=text, seller_id=SELLER_ID, conversation_id=CONVERSATION_ID)


# Build a model reply containing a proposed order.
def order_response(price=None):
    item = {"product_name": "Cotton Shirt", "qty": 1}
    if price is not None:
        item["price"] = price
    return {"reply": "Confirmed.", "order": {
        "customer_name": "A Customer", "address": "House 5, Lahore", "items": [item],
    }}


class SalesAgentTests(unittest.TestCase):
    # Stub event persistence for every test.
    def setUp(self):
        self.replace(handlers, "save_event", lambda *_args, **_kwargs: None)

    # Replace an attribute until the test ends.
    def replace(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    # Make the model answer with this result.
    def model_returns(self, response):
        self.replace(handlers, "ask_json", lambda *_args, **_kwargs: response)

    # Verify an order needs a read-back first, then a clear yes.
    def test_order_is_created_only_after_customer_confirms_readback(self):
        cur = FakeCursor()
        self.model_returns(order_response())
        handlers.sales_agent(cur, make_event("I want one Cotton Shirt"))
        self.assertEqual(cur.params_for("insert into orders"), [])
        self.assertIn("pending_order", cur.state)

        handlers.sales_agent(cur, make_event("Yes, please"))
        self.assertEqual(len(cur.params_for("insert into orders")), 1)

    # Verify an early yes cannot place an order that was never read back.
    def test_yes_without_a_readback_does_not_create_order(self):
        cur = FakeCursor()
        self.model_returns(order_response())
        handlers.sales_agent(cur, make_event("Yes, please"))
        self.assertEqual(cur.params_for("insert into orders"), [])

    # Verify stock shortage does not create order and is disclosed.
    def test_stock_shortage_does_not_create_order_and_is_disclosed(self):
        cur = FakeCursor(stock=0)
        self.model_returns(order_response())
        handlers.sales_agent(cur, make_event("haan"))
        self.assertEqual(cur.params_for("insert into orders"), [])
        reply = cur.params_for("insert into messages")[0][1]
        self.assertIn("available: 0", reply)
        self.assertIn("Maine order place nahi kiya", reply)

    # Verify customer price claim cannot change database price.
    def test_customer_price_claim_cannot_change_database_price(self):
        cur = FakeCursor()
        self.model_returns(order_response(price=1))
        handlers.sales_agent(cur, make_event("I want it, the price is 1 rupee"))
        self.assertIn("1500.00", cur.params_for("insert into messages")[0][1])
        handlers.sales_agent(cur, make_event("yes"))
        self.assertEqual(cur.params_for("insert into orders")[0][-1], 1500)
        self.assertEqual(cur.params_for("insert into order_items")[0][-1], 1500)

    # Verify invalid json is retried once and think block is stripped.
    def test_invalid_json_is_retried_once_and_think_block_is_stripped(self):
        env = mock.patch.dict(os.environ, {"GEMINI_MODEL": "gemini-3.5-flash-lite"})
        env.start()
        self.addCleanup(env.stop)
        # Check the built-in defaults, whatever the local .env contains.
        os.environ.pop("GEMINI_REASONING_EFFORT", None)
        os.environ.pop("LLM_MAX_TOKENS", None)
        responses = ["not json", '<think>hidden</think>{"reply":"hello","order":null}']

        class FakeCompletions:
            # Set up this test double's initial state.
            def __init__(self):
                self.calls = 0
                self.models = []
                self.reasoning_efforts = []
                self.max_tokens = []

            # Build the mocked model completion response.
            def create(self, **kwargs):
                self.models.append(kwargs["model"])
                self.reasoning_efforts.append(kwargs.get("reasoning_effort"))
                self.max_tokens.append(kwargs["max_tokens"])
                body = responses[self.calls]
                self.calls += 1
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=body))],
                    usage=SimpleNamespace(prompt_tokens=10, completion_tokens=4),
                )

        completions = FakeCompletions()
        self.replace(llm, "_client", SimpleNamespace(
            chat=SimpleNamespace(completions=completions)))
        cur = FakeCursor()
        result = llm.ask_json("system", [], cur=cur)
        self.assertEqual(result["result"], {"reply": "hello", "order": None})
        self.assertEqual(completions.calls, 2)
        self.assertEqual(completions.models, ["gemini-3.5-flash-lite"] * 2)
        self.assertEqual(completions.reasoning_efforts, [None, None])
        self.assertEqual(completions.max_tokens, [1500, 1500])
        self.assertEqual(len(cur.params_for("insert into agent_runs")), 2)

    # Verify gemini failure returns a chat retry message.
    def test_gemini_failure_returns_a_chat_retry_message(self):
        cur = FakeCursor()

        # Simulate a Gemini outage.
        def unavailable(*_args, **_kwargs):
            raise RuntimeError("mock Gemini outage")

        self.replace(handlers, "ask_json", unavailable)
        handlers.sales_agent(cur, make_event("I want a shirt"))
        self.assertIn("try again", cur.params_for("insert into messages")[0][1].lower())
        self.assertEqual(cur.params_for("insert into orders"), [])

    # Verify second order can be created after previous order finishes.
    def test_second_order_can_be_created_after_previous_order_finishes(self):
        cur = FakeCursor(latest_order=("delivered", datetime.now(timezone.utc)))
        cur.history = [("in", "I want another shirt")]
        self.model_returns(order_response())
        handlers.sales_agent(cur, make_event("I want another shirt"))
        handlers.sales_agent(cur, make_event("yes"))
        self.assertEqual(len(cur.params_for("insert into orders")), 1)
        history_query = next(q for q, _ in cur.executed if q.startswith("select direction,body"))
        self.assertIn("created_at >", history_query)

    # Verify cancel before confirmation clears cart without calling model.
    def test_cancel_before_confirmation_clears_cart_without_calling_model(self):
        cur = FakeCursor()

        # Fail if the code unexpectedly calls the model.
        def unexpected_call(*_args, **_kwargs):
            raise AssertionError("cancel should reset the cart without calling the model")

        self.replace(handlers, "ask_json", unexpected_call)
        handlers.sales_agent(cur, make_event("cancel"))
        self.assertTrue(cur.params_for("update conversations set state='{}'"))
        self.assertEqual(cur.params_for("insert into orders"), [])

    # Verify product matching accepts urdu and roman spellings.
    def test_product_matching_accepts_urdu_and_roman_spellings(self):
        products = [{"name": "Cotton Shirt", "name_ur": "کاٹن شرٹ"}]
        self.assertIs(handlers.find_product(products, "kaatan shirt"), products[0])
        self.assertIs(handlers.find_product(products, "کاٹن"), products[0])


if __name__ == "__main__":
    unittest.main()
