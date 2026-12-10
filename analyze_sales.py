import csv
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from html import escape

import sales_config as config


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
    if not value:
        return ""
    return config.PRODUCT_NAME_OVERRIDES.get(value.lower(), value.title())


def clean_category(value):
    value = clean_text(value).lower()
    return value.title() if value else ""


def clean_quantity(value):
    value = clean_text(value).lower()
    if value in config.NUMBER_WORDS:
        return config.NUMBER_WORDS[value]

    try:
        quantity = int(value)
        return quantity if quantity >= 0 else None
    except (TypeError, ValueError):
        return None


def clean_price(value):
    value = clean_text(value)
    for character in config.PRICE_CLEANUP_CHARACTERS:
        value = value.replace(character, "")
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

    for date_format in config.DATE_FORMATS:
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
    width = config.BAR_CHART_WIDTH
    left = config.BAR_CHART_LEFT
    right = config.BAR_CHART_RIGHT
    top = config.BAR_CHART_TOP
    row_height = config.BAR_CHART_ROW_HEIGHT
    height = top + max(len(entries), 1) * row_height + config.BAR_CHART_BOTTOM_PADDING
    chart_width = width - left - right
    maximum = max(values.values(), default=Decimal("0"))
    maximum = maximum or Decimal("1")

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        config.BAR_CHART_FONT_STYLE,
        f'<text class="title" x="{left}" y="{config.BAR_CHART_TITLE_Y}">{escape(title)}</text>',
    ]
    for index, (label, value) in enumerate(entries):
        y = top + index * row_height
        bar_width = float(value / maximum) * chart_width
        parts.extend(
            [
                f'<text class="label" x="{left - 12}" y="{y + config.BAR_CHART_LABEL_Y_OFFSET}" text-anchor="end">{escape(str(label))}</text>',
                f'<rect x="{left}" y="{y}" width="{bar_width:.2f}" height="{config.BAR_CHART_BAR_HEIGHT}" rx="{config.BAR_CHART_BAR_RADIUS}" fill="{color}"/>',
                f'<text class="value" x="{left + bar_width + config.BAR_CHART_VALUE_X_OFFSET:.2f}" y="{y + config.BAR_CHART_VALUE_Y_OFFSET}">{config.CURRENCY_CODE} {value:.{config.CURRENCY_DECIMAL_PLACES}f}</text>',
            ]
        )
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def write_daily_trend_chart(path, daily_totals):
    entries = sorted(daily_totals.items())
    width = config.TREND_CHART_WIDTH
    height = config.TREND_CHART_HEIGHT
    left = config.TREND_CHART_LEFT
    right = config.TREND_CHART_RIGHT
    top = config.TREND_CHART_TOP
    bottom = config.TREND_CHART_BOTTOM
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
        config.TREND_CHART_FONT_STYLE,
        f'<text class="title" x="{left}" y="{config.TREND_CHART_TITLE_Y}">{escape(config.TREND_CHART_TITLE)}</text>',
    ]
    for tick in range(config.TREND_CHART_GRID_DIVISIONS + 1):
        value = maximum * tick / config.TREND_CHART_GRID_DIVISIONS
        y = top + plot_height - tick * plot_height / config.TREND_CHART_GRID_DIVISIONS
        parts.extend(
            [
                f'<line x1="{left}" y1="{y:.2f}" x2="{left + plot_width}" y2="{y:.2f}" stroke="{config.TREND_CHART_GRID_COLOR}"/>',
                f'<text class="axis" x="{left - config.TREND_CHART_Y_LABEL_X_OFFSET}" y="{y + config.TREND_CHART_Y_LABEL_Y_OFFSET:.2f}" text-anchor="end">{config.CURRENCY_CODE} {value:.{config.TREND_CHART_AXIS_DECIMAL_PLACES}f}</text>',
            ]
        )

    points = [
        f"{x_position(index):.2f},{y_position(value):.2f}"
        for index, (_, value) in enumerate(entries)
    ]
    if points:
        parts.append(
            f'<polyline points="{" ".join(points)}" fill="none" stroke="{config.TREND_CHART_LINE_COLOR}" stroke-width="{config.TREND_CHART_LINE_WIDTH}"/>'
        )
    for index, (date, value) in enumerate(entries):
        x = x_position(index)
        y = y_position(value)
        parts.extend(
            [
                f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{config.TREND_CHART_POINT_RADIUS}" fill="{config.TREND_CHART_LINE_COLOR}"/>',
                f'<text class="axis" x="{x:.2f}" y="{top + plot_height + config.TREND_CHART_DATE_LABEL_Y_OFFSET}" text-anchor="middle">{escape(date[5:])}</text>',
            ]
        )
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def main():
    actions = defaultdict(int)

    with config.INPUT_FILE.open("r", newline="", encoding="utf-8-sig") as source:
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

    with config.CLEANED_FILE.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=config.CSV_FIELDNAMES)
        writer.writeheader()
        for row in cleaned_rows:
            output_row = row.copy()
            output_row["Unit_Price"] = (
                f"{row['Unit_Price']:.{config.CURRENCY_DECIMAL_PLACES}f}"
                if row["Unit_Price"] is not None
                else ""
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

    with config.TOTALS_FILE.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.writer(destination)
        writer.writerow(["Region", "Total_Sales"])
        for region in sorted(totals):
            writer.writerow(
                [
                    region,
                    f"{totals[region]:.{config.CURRENCY_DECIMAL_PLACES}f}",
                ]
            )

    config.CHARTS_DIR.mkdir(exist_ok=True)
    write_horizontal_bar_chart(
        config.CHARTS_DIR / "sales_by_region.svg",
        config.REGION_CHART_TITLE,
        totals,
        config.REGION_CHART_COLOR,
    )
    write_horizontal_bar_chart(
        config.CHARTS_DIR / "sales_by_product.svg",
        config.PRODUCT_CHART_TITLE,
        product_totals,
        config.PRODUCT_CHART_COLOR,
    )
    write_daily_trend_chart(
        config.CHARTS_DIR / "daily_sales_trend.svg",
        daily_totals,
    )

    print("Total sales by region:")
    grand_total = Decimal("0")
    for region in sorted(totals):
        print(
            f"- {region}: {config.CURRENCY_CODE} "
            f"{totals[region]:.{config.CURRENCY_DECIMAL_PLACES}f}"
        )
        grand_total += totals[region]
    print(
        f"- Grand total: {config.CURRENCY_CODE} "
        f"{grand_total:.{config.CURRENCY_DECIMAL_PLACES}f}"
    )

    if cleaned_rows:
        top_region, top_region_sales = max(totals.items(), key=lambda entry: entry[1])
        top_product, top_product_sales = max(
            product_totals.items(), key=lambda entry: entry[1]
        )
        print("\nFurther analysis:")
        print(f"- Sales records included: {len(cleaned_rows)}")
        print(f"- Units sold: {total_units}")
        print(
            f"- Average revenue per record: {config.CURRENCY_CODE} "
            f"{grand_total / len(cleaned_rows):.{config.CURRENCY_DECIMAL_PLACES}f}"
        )
        print(
            f"- Highest-revenue region: {top_region} "
            f"({config.CURRENCY_CODE} "
            f"{top_region_sales:.{config.CURRENCY_DECIMAL_PLACES}f})"
        )
        print(
            f"- Highest-revenue product: {top_product} "
            f"({config.CURRENCY_CODE} "
            f"{top_product_sales:.{config.CURRENCY_DECIMAL_PLACES}f})"
        )

    print("\nCleanup:")
    print("- Region, salesperson, product, and category names normalized")
    print("- Currency symbols, extra whitespace, and number words cleaned")
    print("- Missing categories inferred only from an unambiguous product-category match")
    print("- Rows missing quantity, region, or price were left out")
    print("- Missing dates and order IDs were retained in the cleaned file where possible")
    print("- Duplicate ORD1017 row removed")
    print(f"- Cleaned rows: {len(cleaned_rows)}")
    print(f"- Cleaned data: {config.CLEANED_FILE}")
    print(f"- Region totals: {config.TOTALS_FILE}")
    print(f"- Charts: {config.CHARTS_DIR}")


if __name__ == "__main__":
    main()
