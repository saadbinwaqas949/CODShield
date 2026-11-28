"""Demo data: one shop ("Demo Store", link /s/demo-store) with five products.

Demo sign-in (local demos only, never a real account): phone 0300 0000001, PIN 1234.
Run once: python seed.py   (safe to run again; it only fills what is missing)
"""
from uuid import uuid4

import psycopg2

import auth
from gateway import hash_phone
from phone_crypto import encrypt_phone

DEMO_PHONE = "03000000001"
DEMO_PIN = "1234"
DEMO_SLUG = "demo-store"
PRODUCTS = [
    ("SHIRT-01", "Cotton Shirt", "کاٹن شرٹ", 1500, 100),
    ("SHOE-01", "Running Shoes", "رننگ شوز", 4500, 25),
    ("CAP-01", "Black Cap", "کالی ٹوپی", 800, 60),
    ("LAWN-01", "Lawn Suit 3 Piece", "لان سوٹ تھری پیس", 2500, 30),
    ("KHUSSA-01", "Khussa", "کھسہ", 1800, 15),
]


def seed_demo(cur):
    cur.execute("select id from sellers where name='Demo Store' order by created_at limit 1")
    row = cur.fetchone()
    if row:
        seller_id = row[0]
    else:
        seller_id = uuid4()
        cur.execute("insert into sellers (id,name) values (%s,'Demo Store')", (seller_id,))
    # Give the demo shop a sign-in and a link if it has none yet.
    cur.execute(
        "update sellers set slug=coalesce(slug,%s), phone_hash=coalesce(phone_hash,%s), "
        "phone_enc=coalesce(phone_enc,%s), pin_hash=coalesce(pin_hash,%s) where id=%s",
        (DEMO_SLUG, hash_phone(DEMO_PHONE), psycopg2.Binary(encrypt_phone(DEMO_PHONE)),
         auth.hash_pin(DEMO_PIN), seller_id))
    for sku, name, name_ur, price, stock in PRODUCTS:
        cur.execute(
            "insert into products (seller_id,sku,name,name_ur,price,stock) values (%s,%s,%s,%s,%s,%s) "
            "on conflict (seller_id,sku) do update set name_ur=excluded.name_ur",
            (seller_id, sku, name, name_ur, price, stock))
    return seller_id


if __name__ == "__main__":
    from db import connect
    conn = connect()
    try:
        cur = conn.cursor()
        seed_demo(cur)
        conn.commit()
        print(f"Demo Store is ready: /s/{DEMO_SLUG}  (seller sign-in: {DEMO_PHONE} / PIN {DEMO_PIN})")
    finally:
        conn.close()
