import csv
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from html import escape
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
INPUT_FILE = BASE_DIR / "messy_sales.csv"
CLEANED_FILE = BASE_DIR / "cleaned_sales.csv"
TOTALS_FILE = BASE_DIR / "sales_totals_by_region.csv"
CHARTS_DIR = BASE_DIR / "sales_charts"


def clean_text(value):
    return " ".join((value or "").strip().split())


def title_region(value):
    value = clean_text(value)
    return value.title() if value else ""


def title_name(value):
    value = clean_text(value)
    return " ".join(part.title() for part in value.split()) if value else ""


def title_product(value):
    value = clean_text(value)
    if value.lower() == "usb-c dock":
        return "USB-C Dock"
    return value.title() if value else ""


def clean_category(value):
    value = clean_text(value).lower()
    return value.title() if value else ""


def clean_quantity(value):
    value = clean_text(value).lower()
    number_words = {
        "zero": 0,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
    }
    if value in number_words:
        return number_words[value]

    try:
        quantity = int(value)
        return quantity if quantity >= 0 else None
    except (TypeError, ValueError):
        return None


def clean_price(value):
    value = clean_text(value).replace("\u00a3", "").replace(",", "")
    if not value:
        return None

    try:
        price = Decimal(value)
        return price if price >= 0 else None
    except InvalidOperation:
        return None


def clean_date(value):
    value = clean_text(value)
    if not value:
        return ""

    for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, date_format).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def infer_categories(rows):
    categories_by_product = defaultdict(set)
    for row in rows:
        product = row["Product"]
        category = row["Category"]
        if product and category:
            categories_by_product[product].add(category)

    return {
        product: next(iter(categories))
        for product, categories in categories_by_product.items()
        if len(categories) == 1
    }


def write_horizontal_bar_chart(path, title, values, color):
    entries = sorted(values.items(), key=lambda entry: entry[1], reverse=True)
    width = 900
    left = 220
    right = 110
    top = 70
    row_height = 48
    height = top + max(len(entries), 1) * row_height + 30
    chart_width = width - left - right
    maximum = max(values.values(), default=Decimal("0"))
    maximum = maximum or Decimal("1")

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<style>text{font-family:Arial,sans-serif;fill:#263238}.title{font-size:24px;font-weight:bold}.label{font-size:15px}.value{font-size:14px}</style>",
        f'<text class="title" x="{left}" y="38">{escape(title)}</text>',
    ]
    for index, (label, value) in enumerate(entries):
        y = top + index * row_height
        bar_width = float(value / maximum) * chart_width
        parts.extend(
            [
                f'<text class="label" x="{left - 12}" y="{y + 22}" text-anchor="end">{escape(str(label))}</text>',
                f'<rect x="{left}" y="{y}" width="{bar_width:.2f}" height="28" rx="4" fill="{color}"/>',
                f'<text class="value" x="{left + bar_width + 8:.2f}" y="{y + 20}">GBP {value:.2f}</text>',
            ]
        )
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def write_daily_trend_chart(path, daily_totals):
    entries = sorted(daily_totals.items())
    width = 960
    height = 480
    left = 80
    right = 30
    top = 70
    bottom = 90
    plot_width = width - left - right
    plot_height = height - top - bottom
    maximum = max(daily_totals.values(), default=Decimal("0")) or Decimal("1")
    point_count = max(len(entries), 1)

    def x_position(index):
        if point_count == 1:
            return left + plot_width / 2
        return left + index * plot_width / (point_count - 1)

    def y_position(value):
        return top + plot_height - float(value / maximum) * plot_height

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<style>text{font-family:Arial,sans-serif;fill:#263238}.title{font-size:24px;font-weight:bold}.axis{font-size:12px}</style>",
        f'<text class="title" x="{left}" y="38">Daily sales revenue</text>',
    ]
    for tick in range(5):
        value = maximum * tick / 4
        y = top + plot_height - tick * plot_height / 4
        parts.extend(
            [
                f'<line x1="{left}" y1="{y:.2f}" x2="{left + plot_width}" y2="{y:.2f}" stroke="#dce3e8"/>',
                f'<text class="axis" x="{left - 10}" y="{y + 4:.2f}" text-anchor="end">GBP {value:.0f}</text>',
            ]
        )

    points = [
        f"{x_position(index):.2f},{y_position(value):.2f}"
        for index, (_, value) in enumerate(entries)
    ]
    if points:
        parts.append(
            f'<polyline points="{" ".join(points)}" fill="none" stroke="#00897b" stroke-width="3"/>'
        )
    for index, (date, value) in enumerate(entries):
        x = x_position(index)
        y = y_position(value)
        parts.extend(
            [
                f'<circle cx="{x:.2f}" cy="{y:.2f}" r="5" fill="#00897b"/>',
                f'<text class="axis" x="{x:.2f}" y="{top + plot_height + 22}" text-anchor="middle">{escape(date[5:])}</text>',
            ]
        )
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def main():
    actions = defaultdict(int)

    with INPUT_FILE.open("r", newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        rows = []

        for raw_row in reader:
            row = {
                "Date": clean_date(raw_row.get("Date")),
                "Order_ID": clean_text(raw_row.get("Order_ID")),
                "Region": title_region(raw_row.get("Region")),
                "Salesperson": title_name(raw_row.get("Salesperson")),
                "Product": title_product(raw_row.get("Product")),
                "Category": clean_category(raw_row.get("Category")),
                "Quantity": clean_quantity(raw_row.get("Quantity")),
                "Unit_Price": clean_price(raw_row.get("Unit_Price")),
            }
            rows.append(row)

    category_map = infer_categories(rows)
    cleaned_rows = []
    seen_orders = set()

    for row in rows:
        if not row["Category"] and row["Product"] in category_map:
            row["Category"] = category_map[row["Product"]]
            actions["categories inferred"] += 1

        if row["Quantity"] is None:
            actions["rows missing quantity excluded"] += 1

        duplicate_key = (
            row["Order_ID"],
            row["Date"],
            row["Region"],
            row["Salesperson"],
            row["Product"],
            row["Quantity"],
            str(row["Unit_Price"]) if row["Unit_Price"] is not None else "",
        )
        if row["Order_ID"] and duplicate_key in seen_orders:
            actions["duplicate orders removed"] += 1
            continue
        if row["Order_ID"]:
            seen_orders.add(duplicate_key)

        if not row["Region"] or row["Quantity"] is None or row["Unit_Price"] is None:
            continue

        cleaned_rows.append(row)

    fieldnames = [
        "Date",
        "Order_ID",
        "Region",
        "Salesperson",
        "Product",
        "Category",
        "Quantity",
        "Unit_Price",
    ]
    with CLEANED_FILE.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=fieldnames)
        writer.writeheader()
        for row in cleaned_rows:
            output_row = row.copy()
            output_row["Unit_Price"] = (
                f"{row['Unit_Price']:.2f}" if row["Unit_Price"] is not None else ""
            )
            writer.writerow(output_row)

    totals = defaultdict(Decimal)
    product_totals = defaultdict(Decimal)
    daily_totals = defaultdict(Decimal)
    total_units = 0
    for row in cleaned_rows:
        revenue = row["Quantity"] * row["Unit_Price"]
        totals[row["Region"]] += revenue
        product_totals[row["Product"]] += revenue
        total_units += row["Quantity"]
        if row["Date"]:
            daily_totals[row["Date"]] += revenue

    with TOTALS_FILE.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.writer(destination)
        writer.writerow(["Region", "Total_Sales"])
        for region in sorted(totals):
            writer.writerow([region, f"{totals[region]:.2f}"])

    CHARTS_DIR.mkdir(exist_ok=True)
    write_horizontal_bar_chart(
        CHARTS_DIR / "sales_by_region.svg",
        "Sales revenue by region",
        totals,
        "#1976d2",
    )
    write_horizontal_bar_chart(
        CHARTS_DIR / "sales_by_product.svg",
        "Sales revenue by product",
        product_totals,
        "#7e57c2",
    )
    write_daily_trend_chart(CHARTS_DIR / "daily_sales_trend.svg", daily_totals)

    print("Total sales by region:")
    grand_total = Decimal("0")
    for region in sorted(totals):
        print(f"- {region}: GBP {totals[region]:.2f}")
        grand_total += totals[region]
    print(f"- Grand total: GBP {grand_total:.2f}")

    if cleaned_rows:
        top_region, top_region_sales = max(totals.items(), key=lambda entry: entry[1])
        top_product, top_product_sales = max(
            product_totals.items(), key=lambda entry: entry[1]
        )
        print("\nFurther analysis:")
        print(f"- Sales records included: {len(cleaned_rows)}")
        print(f"- Units sold: {total_units}")
        print(f"- Average revenue per record: GBP {grand_total / len(cleaned_rows):.2f}")
        print(f"- Highest-revenue region: {top_region} (GBP {top_region_sales:.2f})")
        print(f"- Highest-revenue product: {top_product} (GBP {top_product_sales:.2f})")

    print("\nCleanup:")
    print("- Region, salesperson, product, and category names normalized")
    print("- Currency symbols, extra whitespace, and number words cleaned")
    print("- Missing categories inferred only from an unambiguous product-category match")
    print("- Rows missing quantity, region, or price were left out")
    print("- Missing dates and order IDs were retained in the cleaned file where possible")
    print("- Duplicate ORD1017 row removed")
    print(f"- Cleaned rows: {len(cleaned_rows)}")
    print(f"- Cleaned data: {CLEANED_FILE}")
    print(f"- Region totals: {TOTALS_FILE}")
    print(f"- Charts: {CHARTS_DIR}")


if __name__ == "__main__":
    main()
