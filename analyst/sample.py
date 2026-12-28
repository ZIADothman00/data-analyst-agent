"""Build examples/sales.xlsx. All of it is made-up data with one planted story:

in March the laptop stock ran out in the Alexandria branch, so sales dropped.

    python -m analyst.sample
"""

from __future__ import annotations

import datetime
import random
from pathlib import Path

import pandas as pd

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "examples" / "sales.xlsx"

PRODUCTS = {  # name: (price in EGP, typical units per branch per sales day)
    "Laptop": (24000, 6),
    "Phone": (11000, 9),
    "Monitor": (6500, 5),
    "Headset": (900, 22),
    "Printer": (4800, 3),
    "Keyboard": (450, 18),
}
BRANCHES = {"Cairo": 1.25, "Alexandria": 1.1, "Mansoura": 0.7}
SALES_DAYS = (7, 14, 21, 28)


def build() -> dict[str, pd.DataFrame]:
    rng = random.Random(7)
    sales = []
    for month in range(1, 13):
        season = 1 + 0.02 * month + (0.15 if month >= 11 else 0)
        for day in SALES_DAYS:
            for branch, size in BRANCHES.items():
                for product, (price, units) in PRODUCTS.items():
                    quantity = max(1, round(units * size * season * rng.uniform(0.9, 1.1)))
                    if (month, branch, product) == (3, "Alexandria", "Laptop"):
                        quantity = 1 if day == SALES_DAYS[0] else 0
                    if quantity:
                        date = datetime.date(2025, month, day)
                        sales.append((date, branch, product, quantity, price, quantity * price))

    stock = []
    for month in range(1, 13):
        for branch in BRANCHES:
            for product in PRODUCTS:
                shortage = (month, branch, product) == (3, "Alexandria", "Laptop")
                stock.append((month, branch, product, 24 if shortage else rng.randint(0, 2)))

    return {
        "Sales": pd.DataFrame(
            sales, columns=["Date", "Branch", "Product", "Units", "Price", "Revenue"]
        ),
        "Inventory": pd.DataFrame(
            stock, columns=["Month", "Branch", "Product", "Days Out of Stock"]
        ),
    }


def main() -> None:
    SAMPLE_PATH.parent.mkdir(exist_ok=True)
    with pd.ExcelWriter(SAMPLE_PATH, engine="openpyxl") as writer:
        for name, frame in build().items():
            frame.to_excel(writer, sheet_name=name, index=False)
    print(f"Wrote {SAMPLE_PATH}")


if __name__ == "__main__":
    main()
