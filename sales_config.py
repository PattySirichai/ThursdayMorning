"""Input, output, parsing, currency, and chart settings for sales analysis."""

from pathlib import Path

# Project paths
BASE_DIR = Path(__file__).resolve().parent
INPUT_FILE = BASE_DIR / "messy_sales.csv"
CLEANED_FILE = BASE_DIR / "cleaned_sales.csv"
TOTALS_FILE = BASE_DIR / "sales_totals_by_region.csv"
CHARTS_DIR = BASE_DIR / "sales_charts"

# Input cleanup and output format
NUMBER_WORDS = {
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
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")
PRICE_CLEANUP_CHARACTERS = ("\u00a3", ",")
PRODUCT_NAME_OVERRIDES = {"usb-c dock": "USB-C Dock"}
CSV_FIELDNAMES = (
    "Date", "Order_ID", "Region", "Salesperson",
    "Product", "Category", "Quantity", "Unit_Price",
)
CURRENCY_CODE = "GBP"
CURRENCY_DECIMAL_PLACES = 2

# Horizontal bar chart layout and styling
BAR_CHART_WIDTH = 900
BAR_CHART_LEFT = 220
BAR_CHART_RIGHT = 110
BAR_CHART_TOP = 70
BAR_CHART_ROW_HEIGHT = 48
BAR_CHART_BOTTOM_PADDING = 30
BAR_CHART_BAR_HEIGHT = 28
BAR_CHART_BAR_RADIUS = 4
BAR_CHART_TITLE_Y = 38
BAR_CHART_LABEL_Y_OFFSET = 22
BAR_CHART_VALUE_X_OFFSET = 8
BAR_CHART_VALUE_Y_OFFSET = 20
BAR_CHART_FONT_STYLE = (
    "<style>text{font-family:Arial,sans-serif;fill:#263238}"
    ".title{font-size:24px;font-weight:bold}"
    ".label{font-size:15px}.value{font-size:14px}</style>"
)
REGION_CHART_TITLE = "Sales revenue by region"
REGION_CHART_COLOR = "#1976d2"
PRODUCT_CHART_TITLE = "Sales revenue by product"
PRODUCT_CHART_COLOR = "#7e57c2"

# Daily trend chart layout and styling
TREND_CHART_WIDTH = 960
TREND_CHART_HEIGHT = 480
TREND_CHART_LEFT = 80
TREND_CHART_RIGHT = 30
TREND_CHART_TOP = 70
TREND_CHART_BOTTOM = 90
TREND_CHART_GRID_DIVISIONS = 4
TREND_CHART_AXIS_DECIMAL_PLACES = 0
TREND_CHART_POINT_RADIUS = 5
TREND_CHART_LINE_WIDTH = 3
TREND_CHART_TITLE_Y = 38
TREND_CHART_Y_LABEL_X_OFFSET = 10
TREND_CHART_Y_LABEL_Y_OFFSET = 4
TREND_CHART_DATE_LABEL_Y_OFFSET = 22
TREND_CHART_GRID_COLOR = "#dce3e8"
TREND_CHART_LINE_COLOR = "#00897b"
TREND_CHART_FONT_STYLE = (
    "<style>text{font-family:Arial,sans-serif;fill:#263238}"
    ".title{font-size:24px;font-weight:bold}.axis{font-size:12px}</style>"
)
TREND_CHART_TITLE = "Daily sales revenue"
