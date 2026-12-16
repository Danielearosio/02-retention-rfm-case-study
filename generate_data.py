#!/usr/bin/env python3
"""Genera un dataset SINTETICO di e-commerce (file CSV).

I dati sono inventati: servono per esercitarsi e per rendere il progetto
riproducibile da chiunque. Il dataset contiene tre fenomeni "nascosti" che
l'analisi deve far emergere:

  1. i clienti acquisiti con paid_social tornano molto meno degli altri;
  2. a novembre 2025 la soglia di spedizione gratuita sale da 29 a 49 euro:
     i riacquisti calano e i carrelli diventano un po' piu' grandi;
  3. novembre e dicembre sono mesi di picco (stagionalita').

Uso:
    python generate_data.py            # scrive data/*.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
SEED = 42
START = pd.Timestamp("2024-07-01")
END = pd.Timestamp("2026-06-30")
CHANGE_DATE = pd.Timestamp("2025-11-01")      # nuova soglia di spedizione gratuita
FREE_SHIPPING_BEFORE, FREE_SHIPPING_AFTER, SHIPPING_FEE = 29.0, 49.0, 4.90
N_CUSTOMERS = 6000

CHANNELS = ["organic", "search_ads", "paid_social", "email", "referral"]
CHANNEL_P = [0.30, 0.25, 0.20, 0.10, 0.15]
# probabilita' mensile di base di fare un nuovo ordine
CHANNEL_RATE = {"organic": 0.15, "search_ads": 0.12, "paid_social": 0.07, "email": 0.18, "referral": 0.20}
SEASONALITY = {11: 1.35, 12: 1.25, 1: 0.90, 7: 0.85, 8: 0.80}

REGIONS = ["Lombardia", "Lazio", "Campania", "Veneto", "Piemonte",
           "Emilia-Romagna", "Sicilia", "Toscana", "Puglia", "Altre regioni"]
REGION_P = [0.20, 0.13, 0.11, 0.09, 0.08, 0.08, 0.07, 0.07, 0.06, 0.11]

CATALOG = {
    "Elettronica": (80, ["Cuffie wireless", "Caricatore USB-C", "Powerbank", "Speaker bluetooth",
                         "Webcam HD", "Mouse wireless", "Tastiera meccanica", "Smartwatch"]),
    "Casa": (35, ["Lampada da scrivania", "Set pentole", "Plaid", "Aspirapolvere portatile",
                  "Bollitore", "Organizer cucina", "Cuscino memory", "Diffusore ambiente"]),
    "Sport": (45, ["Tappetino yoga", "Manubri regolabili", "Borraccia termica", "Corda per saltare",
                   "Fascia cardio", "Zaino running", "Elastici fitness", "Foam roller"]),
    "Abbigliamento": (40, ["T-shirt tecnica", "Felpa con cappuccio", "Giacca antivento", "Jeans slim",
                           "Sneakers urbane", "Cappello in lana", "Calze sportive", "Zaino urban"]),
    "Libri": (15, ["Manuale SQL", "Guida Python", "Statistica pratica", "Data storytelling",
                   "Java moderno", "Machine learning base", "Romanzo giallo", "Saggio di economia"]),
}
VARIANTS = [("Base", 1.0), ("Plus", 1.3), ("Pro", 1.7)]


def build_products(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for category, (base_price, names) in CATALOG.items():
        for name in names:
            for variant, factor in VARIANTS:
                price = base_price * factor * rng.lognormal(0, 0.35)
                price = max(4.99, round(price) - 0.01)
                rows.append({
                    "name": f"{name} {variant}",
                    "category": category,
                    "price": price,
                    "unit_cost": round(price * rng.uniform(0.45, 0.75), 2),
                })
    products = pd.DataFrame(rows)
    products.insert(0, "product_id", np.arange(1, len(products) + 1))
    return products


def build_customers(rng: np.random.Generator) -> pd.DataFrame:
    span = (END - START).days
    offsets = (rng.beta(1.4, 1.0, N_CUSTOMERS) * span).astype(int)   # piu' iscritti verso la fine
    customers = pd.DataFrame({
        "customer_id": np.arange(1, N_CUSTOMERS + 1),
        "signup_date": START + pd.to_timedelta(offsets, unit="D"),
        "acquisition_channel": rng.choice(CHANNELS, N_CUSTOMERS, p=CHANNEL_P),
        "region": rng.choice(REGIONS, N_CUSTOMERS, p=REGION_P),
    })
    return customers.sort_values("signup_date", kind="stable").reset_index(drop=True).assign(
        customer_id=lambda d: np.arange(1, len(d) + 1))


def order_dates_for(customer, multiplier, rng) -> list:
    """Data del primo ordine (= iscrizione) piu' i riacquisti, simulati a passi settimanali."""
    signup = customer.signup_date
    dates = [signup]
    n_weeks = (END - signup).days // 7
    if n_weeks < 1:
        return dates
    weeks = np.arange(1, n_weeks + 1)
    candidate = signup.to_datetime64() + (weeks * 7).astype("timedelta64[D]")
    months = candidate.astype("datetime64[M]").astype(int) % 12 + 1
    season = np.array([SEASONALITY.get(int(m), 1.0) for m in months])
    rate = CHANNEL_RATE[customer.acquisition_channel] * multiplier * np.exp(-weeks * 7 / 360) * season
    drop = 0.35 if customer.acquisition_channel == "paid_social" else 0.50
    rate = rate * np.where(candidate >= CHANGE_DATE.to_datetime64(), drop, 1.0)
    hit = rng.random(n_weeks) < 1 - np.exp(-rate * 7 / 30)
    for d in candidate[hit]:
        d = pd.Timestamp(d) + pd.Timedelta(days=int(rng.integers(0, 7)))
        if d <= END:
            dates.append(d)
    return dates


def build_orders(customers, products, rng):
    popularity = 1 / np.arange(1, len(products) + 1) ** 0.8
    rng.shuffle(popularity)
    popularity = popularity / popularity.sum()
    prices = products["price"].to_numpy()

    orders, items = [], []
    order_id, item_id = 1, 1
    for customer in customers.itertuples():
        multiplier = rng.gamma(2.0, 0.5)               # alcuni clienti sono piu' attivi di altri
        for date in sorted(order_dates_for(customer, multiplier, rng)):
            after = date >= CHANGE_DATE
            n_items = rng.choice([1, 2, 3, 4], p=[0.42, 0.30, 0.19, 0.09] if after else [0.50, 0.28, 0.15, 0.07])
            black_friday = date.month == 11 and date.day >= 20
            discount = int(rng.choice([0, 10, 20], p=[0.35, 0.35, 0.30] if black_friday else [0.75, 0.17, 0.08]))
            chosen = rng.choice(len(products), n_items, replace=False, p=popularity)
            subtotal = 0.0
            for idx in chosen:
                qty = 1 if rng.random() < 0.85 else 2
                items.append((item_id, order_id, int(products.product_id[idx]), qty, float(prices[idx])))
                subtotal += qty * prices[idx]
                item_id += 1
            subtotal *= 1 - discount / 100
            threshold = FREE_SHIPPING_AFTER if after else FREE_SHIPPING_BEFORE
            orders.append((order_id, customer.customer_id, date.strftime("%Y-%m-%d"),
                           str(rng.choice(["completed", "cancelled", "refunded"], p=[0.94, 0.04, 0.02])),
                           0.0 if subtotal >= threshold else SHIPPING_FEE, discount))
            order_id += 1
    orders = pd.DataFrame(orders, columns=["order_id", "customer_id", "order_date", "status",
                                           "shipping_fee", "discount_pct"])
    items = pd.DataFrame(items, columns=["order_item_id", "order_id", "product_id", "quantity", "unit_price"])
    return orders, items


def main() -> None:
    rng = np.random.default_rng(SEED)
    products = build_products(rng)
    customers = build_customers(rng)
    orders, items = build_orders(customers, products, rng)

    data_dir = BASE / "data"
    data_dir.mkdir(exist_ok=True)
    customers_out = customers.assign(signup_date=customers.signup_date.dt.strftime("%Y-%m-%d"))
    tables = {"customers": customers_out, "products": products, "orders": orders, "order_items": items}
    for name, df in tables.items():
        df.to_csv(data_dir / f"{name}.csv", index=False)

    print(f"Creati i CSV in data/: {len(customers)} clienti, {len(products)} prodotti, "
          f"{len(orders)} ordini, {len(items)} righe ordine")


if __name__ == "__main__":
    main()
