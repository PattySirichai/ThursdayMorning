"""Clean the sales CSV, summarize revenue, and create SVG charts."""

import csv
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from html import escape

import sales_config as config


def clean_text(value):
    """Trim text and collapse repeated whitespace."""
    return " ".join((value or "").split())


def clean_name(value, overrides=None):
    """Normalize names, applying explicit capitalization for known products."""
    value = clean_text(value)
    return (overrides or {}).get(value.lower(), value.title())


def clean_quantity(value):
    value = clean_text(value).lower()
    if value in config.NUMBER_WORDS:
        return config.NUMBER_WORDS[value]
    try:
        quantity = int(value)
        return quantity if quantity >= 0 else None
    except ValueError:
        return None


def clean_price(value):
    value = clean_text(value)
    for character in config.PRICE_CLEANUP_CHARACTERS:
        value = value.replace(character, "")
    try:
        price = Decimal(value)
        return price if price >= 0 else None
    except InvalidOperation:
        return None


def clean_date(value):
    value = clean_text(value)
    for date_format in config.DATE_FORMATS:
        try:
            return datetime.strptime(value, date_format).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def clean_sales_row(raw_row):
    """Convert one input row to the normalized output format."""
    return {
        "Date": clean_date(raw_row.get("Date")),
        "Order_ID": clean_text(raw_row.get("Order_ID")),
        "Region": clean_name(raw_row.get("Region")),
        "Salesperson": clean_name(raw_row.get("Salesperson")),
        "Product": clean_name(raw_row.get("Product"), config.PRODUCT_NAME_OVERRIDES),
        "Category": clean_name(raw_row.get("Category")),
        "Quantity": clean_quantity(raw_row.get("Quantity")),
        "Unit_Price": clean_price(raw_row.get("Unit_Price")),
    }


def infer_categories(rows):
    categories_by_product = defaultdict(set)
    for row in rows:
        if row["Product"] and row["Category"]:
            categories_by_product[row["Product"]].add(row["Category"])
    # Infer a category only when every known row for that product agrees.
    return {
        product: next(iter(categories))
        for product, categories in categories_by_product.items()
        if len(categories) == 1
    }


def clean_sales_rows(rows):
    category_by_product = infer_categories(rows)
    cleaned_rows, inferred_count, duplicate_count = [], 0, 0
    seen_orders = set()

    for row in rows:
        if not row["Category"] and row["Product"] in category_by_product:
            row["Category"] = category_by_product[row["Product"]]
            inferred_count += 1

        duplicate_key = (
            row["Order_ID"], row["Date"], row["Region"], row["Salesperson"],
            row["Product"], row["Quantity"],
            str(row["Unit_Price"]) if row["Unit_Price"] is not None else "",
        )
        # Only remove exact duplicate rows when an order ID is available.
        if row["Order_ID"] and duplicate_key in seen_orders:
            duplicate_count += 1
            continue
        if row["Order_ID"]:
            seen_orders.add(duplicate_key)

        if row["Region"] and row["Quantity"] is not None and row["Unit_Price"] is not None:
            cleaned_rows.append(row)

    return cleaned_rows, inferred_count, duplicate_count


def format_amount(amount, decimal_places=config.CURRENCY_DECIMAL_PLACES):
    return f"{amount:.{decimal_places}f}"


def format_currency(amount, decimal_places=config.CURRENCY_DECIMAL_PLACES):
    return f"{config.CURRENCY_CODE} {format_amount(amount, decimal_places)}"


def start_svg(width, height, font_style, title, title_x, title_y):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        font_style,
        f'<text class="title" x="{title_x}" y="{title_y}">{escape(title)}</text>',
    ]


def write_svg(path, parts):
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def write_horizontal_bar_chart(path, title, values, color):
    entries = sorted(values.items(), key=lambda entry: entry[1], reverse=True)
    width, left = config.BAR_CHART_WIDTH, config.BAR_CHART_LEFT
    row_height = config.BAR_CHART_ROW_HEIGHT
    height = (
        config.BAR_CHART_TOP
        + max(len(entries), 1) * row_height
        + config.BAR_CHART_BOTTOM_PADDING
    )
    plot_width = width - left - config.BAR_CHART_RIGHT
    maximum = max(values.values(), default=Decimal("0")) or Decimal("1")
    parts = start_svg(
        width, height, config.BAR_CHART_FONT_STYLE, title,
        left, config.BAR_CHART_TITLE_Y,
    )

    for index, (label, amount) in enumerate(entries):
        y = config.BAR_CHART_TOP + index * row_height
        bar_width = float(amount / maximum) * plot_width
        parts.extend([
            f'<text class="label" x="{left - 12}" y="{y + config.BAR_CHART_LABEL_Y_OFFSET}" text-anchor="end">{escape(str(label))}</text>',
            f'<rect x="{left}" y="{y}" width="{bar_width:.2f}" height="{config.BAR_CHART_BAR_HEIGHT}" rx="{config.BAR_CHART_BAR_RADIUS}" fill="{color}"/>',
            f'<text class="value" x="{left + bar_width + config.BAR_CHART_VALUE_X_OFFSET:.2f}" y="{y + config.BAR_CHART_VALUE_Y_OFFSET}">{format_currency(amount)}</text>',
        ])
    write_svg(path, parts)


def write_daily_trend_chart(path, daily_totals):
    entries = sorted(daily_totals.items())
    width, height = config.TREND_CHART_WIDTH, config.TREND_CHART_HEIGHT
    left, top = config.TREND_CHART_LEFT, config.TREND_CHART_TOP
    plot_width = width - left - config.TREND_CHART_RIGHT
    plot_height = height - top - config.TREND_CHART_BOTTOM
    maximum = max(daily_totals.values(), default=Decimal("0")) or Decimal("1")
    point_count = max(len(entries), 1)

    def x_position(index):
        return left + (
            index * plot_width / (point_count - 1)
            if point_count > 1 else plot_width / 2
        )

    def y_position(amount):
        return top + plot_height - float(amount / maximum) * plot_height

    parts = start_svg(
        width, height, config.TREND_CHART_FONT_STYLE, config.TREND_CHART_TITLE,
        left, config.TREND_CHART_TITLE_Y,
    )
    for tick in range(config.TREND_CHART_GRID_DIVISIONS + 1):
        amount = maximum * tick / config.TREND_CHART_GRID_DIVISIONS
        y = top + plot_height - tick * plot_height / config.TREND_CHART_GRID_DIVISIONS
        parts.extend([
            f'<line x1="{left}" y1="{y:.2f}" x2="{left + plot_width}" y2="{y:.2f}" stroke="{config.TREND_CHART_GRID_COLOR}"/>',
            f'<text class="axis" x="{left - config.TREND_CHART_Y_LABEL_X_OFFSET}" y="{y + config.TREND_CHART_Y_LABEL_Y_OFFSET:.2f}" text-anchor="end">{format_currency(amount, config.TREND_CHART_AXIS_DECIMAL_PLACES)}</text>',
        ])

    points = [
        f"{x_position(index):.2f},{y_position(amount):.2f}"
        for index, (_, amount) in enumerate(entries)
    ]
    if points:
        parts.append(
            f'<polyline points="{" ".join(points)}" fill="none" stroke="{config.TREND_CHART_LINE_COLOR}" stroke-width="{config.TREND_CHART_LINE_WIDTH}"/>'
        )
    for index, (date, amount) in enumerate(entries):
        x, y = x_position(index), y_position(amount)
        parts.extend([
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{config.TREND_CHART_POINT_RADIUS}" fill="{config.TREND_CHART_LINE_COLOR}"/>',
            f'<text class="axis" x="{x:.2f}" y="{top + plot_height + config.TREND_CHART_DATE_LABEL_Y_OFFSET}" text-anchor="middle">{escape(date[5:])}</text>',
        ])
    write_svg(path, parts)


def read_sales_rows():
    with config.INPUT_FILE.open("r", newline="", encoding="utf-8-sig") as source:
        return [clean_sales_row(row) for row in csv.DictReader(source)]


def write_cleaned_sales(rows):
    with config.CLEANED_FILE.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=config.CSV_FIELDNAMES)
        writer.writeheader()
        for row in rows:
            output_row = row.copy()
            output_row["Unit_Price"] = format_amount(row["Unit_Price"])
            writer.writerow(output_row)


def calculate_totals(rows):
    region_totals, product_totals, daily_totals = (
        defaultdict(Decimal), defaultdict(Decimal), defaultdict(Decimal)
    )
    total_units = 0
    for row in rows:
        revenue = row["Quantity"] * row["Unit_Price"]
        region_totals[row["Region"]] += revenue
        product_totals[row["Product"]] += revenue
        total_units += row["Quantity"]
        if row["Date"]:
            daily_totals[row["Date"]] += revenue
    return region_totals, product_totals, daily_totals, total_units


def write_region_totals(region_totals):
    with config.TOTALS_FILE.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.writer(destination)
        writer.writerow(["Region", "Total_Sales"])
        writer.writerows(
            (region, format_amount(region_totals[region]))
            for region in sorted(region_totals)
        )


def write_charts(region_totals, product_totals, daily_totals):
    config.CHARTS_DIR.mkdir(exist_ok=True)
    write_horizontal_bar_chart(
        config.CHARTS_DIR / "sales_by_region.svg", config.REGION_CHART_TITLE,
        region_totals, config.REGION_CHART_COLOR,
    )
    write_horizontal_bar_chart(
        config.CHARTS_DIR / "sales_by_product.svg", config.PRODUCT_CHART_TITLE,
        product_totals, config.PRODUCT_CHART_COLOR,
    )
    write_daily_trend_chart(
        config.CHARTS_DIR / "daily_sales_trend.svg", daily_totals
    )


def print_report(rows, region_totals, product_totals, total_units,
                 inferred_count, duplicate_count):
    grand_total = sum(region_totals.values(), Decimal("0"))
    print("Total sales by region:")
    for region in sorted(region_totals):
        print(f"- {region}: {format_currency(region_totals[region])}")
    print(f"- Grand total: {format_currency(grand_total)}")

    if rows:
        top_region, region_revenue = max(region_totals.items(), key=lambda item: item[1])
        top_product, product_revenue = max(product_totals.items(), key=lambda item: item[1])
        print("\nFurther analysis:")
        print(f"- Sales records included: {len(rows)}")
        print(f"- Units sold: {total_units}")
        print(f"- Average revenue per record: {format_currency(grand_total / len(rows))}")
        print(f"- Highest-revenue region: {top_region} ({format_currency(region_revenue)})")
        print(f"- Highest-revenue product: {top_product} ({format_currency(product_revenue)})")

    print("\nCleanup:")
    print("- Region, salesperson, product, and category names normalized")
    print("- Currency symbols, extra whitespace, and number words cleaned")
    print(f"- Missing categories inferred from one matching product category: {inferred_count}")
    print("- Rows missing quantity, region, or price were left out")
    print("- Missing dates and order IDs were retained in the cleaned file where possible")
    print(f"- Duplicate rows removed: {duplicate_count}")
    print(f"- Cleaned rows: {len(rows)}")
    print(f"- Cleaned data: {config.CLEANED_FILE}")
    print(f"- Region totals: {config.TOTALS_FILE}")
    print(f"- Charts: {config.CHARTS_DIR}")


def main():
    cleaned_rows, inferred_count, duplicate_count = clean_sales_rows(read_sales_rows())
    write_cleaned_sales(cleaned_rows)
    region_totals, product_totals, daily_totals, total_units = calculate_totals(cleaned_rows)
    write_region_totals(region_totals)
    write_charts(region_totals, product_totals, daily_totals)
    print_report(
        cleaned_rows, region_totals, product_totals, total_units,
        inferred_count, duplicate_count,
    )


if __name__ == "__main__":
    main()
