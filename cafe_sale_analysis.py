import argparse
from pathlib import Path
import pandas as pd
from tempfile import TemporaryDirectory
import matplotlib
import matplotlib.pyplot as plt

REQUIRED_COLUMNS = (
    "Transaction ID",
    "Item",
    "Quantity",
    "Price Per Unit",
    "Total Spent",
    "Payment Method",
    "Location",
    "Transaction Date",
)

WEEKDAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

MISSING_TOKENS = ("", "ERROR", "UNKNOWN")


def to_number(values: pd.Series) -> pd.Series:
    numbers = pd.to_numeric(values, errors="coerce")
    return numbers.mask(numbers.isin([float("inf"), float("-inf")]))


def normalize_missing_text(values: pd.Series) -> pd.Series:
    text = values.astype("string").str.strip()
    return text.mask(text.str.upper().isin(MISSING_TOKENS))


def clean_sales(raw: pd.DataFrame) -> pd.DataFrame:
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in raw]

    if missing_columns:
        raise ValueError("Missing columns:" + ",".join(missing_columns))

    cleaned = raw.copy()
    for column in REQUIRED_COLUMNS:
        cleaned[column] = normalize_missing_text(raw[column])

    print("ddsds")
    quantity = to_number(cleaned["Quantity"])
    valid_quantity = (quantity > 0) & (quantity % 1 == 0)
    quantity = quantity.where(valid_quantity)
    recorded_price = to_number(cleaned["Price Per Unit"]).astype("Float64")
    recorded_total = to_number(cleaned["Total Spent"]).astype("Float64")

    #   print("is running 3")
    price_summary = recorded_price.groupby(cleaned["Item"]).agg(["nunique", "min"])
    fixed_postive_price = price_summary["nunique"].eq(1) & price_summary["min"].gt(0)
    price_by_item = price_summary.loc[fixed_postive_price, "min"]
    inferred_price = cleaned["Item"].map(price_by_item)
    unit_price = recorded_price.fillna(inferred_price)

    price_source = pd.Series("Unavailable", index=raw.index, dtype="string")
    price_source.loc[recorded_price.notna()] = "Recorded"
    price_source.loc[recorded_price.isna() & inferred_price.notna()] = (
        "Inferred from item"
    )

    calculated_total = quantity * unit_price.where(unit_price.gt(0))

    calculated_total = calculated_total.where(calculated_total.lt(float("inf")))
    need_total = recorded_total.isna() & calculated_total.notna()
    total_source = pd.Series("Unavailable", index=raw.index, dtype="string")
    total_source.loc[recorded_total.notna()] = "Recorded"
    total_source.loc[need_total & recorded_price.notna()] = (
        "Calculated from recorded unit price"
    )
    total_source.loc[need_total & recorded_price.isna()] = (
        "Calculated from inferred unit price"
    )

    cleaned["Quantity"] = quantity
    cleaned["Total Source"] = total_source
    cleaned["Price Per Unit"] = unit_price
    cleaned["Price Source"] = price_source
    cleaned["Total Spent"] = recorded_total.fillna(calculated_total)
    cleaned["Transaction Date"] = pd.to_datetime(
        cleaned["Transaction Date"], errors="coerce"
    )
    return cleaned


def top_items_with_unknown(values: pd.Series) -> pd.Series:
    known = values.drop(index="Unknown", errors="ignore").dropna().nlargest(5)
    unknown = values.loc[values.index == "Unknown"].dropna()
    return pd.concat([known, unknown])


def sales_breakdowns(cleaned: pd.DataFrame) -> dict[str, pd.Series]:
    dated_sales = cleaned.dropna(subset=["Transaction Date", "Total Spent"])
    months = dated_sales["Transaction Date"].dt.to_period("M")
    monthly_sales = dated_sales.groupby(months)["Total Spent"].sum().sort_index()
    if not monthly_sales.empty:
        monthly_range = pd.period_range(
            monthly_sales.index.min(), monthly_sales.index.max(), freq="M"
        )
        monthly_sales = monthly_sales.reindex(monthly_range)

    daily_sales = dated_sales.groupby("Transaction Date")["Total Spent"].sum()
    weekday_sales = daily_sales.groupby(daily_sales.index.day_of_week).agg(
        ["mean", "sum"]
    )
    weekday_sales = weekday_sales.reindex(range(7))
    weekday_sales.index = WEEKDAYS

    items = cleaned["Item"].fillna("Unknown")
    payment_methods = cleaned["Payment Method"].fillna("Unknown")
    locations = cleaned["Location"].fillna("Unknown")
    item_summary = cleaned.groupby(items)[["Quantity", "Total Spent"]].sum(min_count=1)
    known_items = item_summary.drop(index="Unknown", errors="ignore")

    payment_sales = cleaned.groupby(payment_methods)["Total Spent"].sum(min_count=1)
    location_sales = cleaned.groupby(locations)["Total Spent"].sum(min_count=1)
    return {
        "monthly_sales": monthly_sales,
        "weekday_average": weekday_sales["mean"],
        "weekday_total": weekday_sales["sum"],
        "top_by_sales": top_items_with_unknown(item_summary["Total Spent"]),
        "top_by_quantity": top_items_with_unknown(item_summary["Quantity"]),
        "payment_sales": payment_sales.sort_values(ascending=False),
        "location_sales": location_sales.sort_values(ascending=False),
    }


def draw_bars(ax, values: pd.Series, title: str, label: str, decimals: int = 1) -> None:
    ax.set_title(title)
    ax.set_xlabel(label)
    values = values.dropna()
    if values.empty:
        ax.text(
            0.5,
            0.5,
            "No data available",
            ha="center",
            va="center",
            transform=ax.transAxes,
        )
        return
    colors = ["gray" if name == "Unknown" else "tab:blue" for name in values.index]
    bars = ax.barh(values.index, values, color=colors)
    ax.invert_yaxis()
    labels = [f"{value:,.{decimals}f}" for value in values]
    ax.bar_label(bars, label=labels, padding=4)
    ax.margins(x=0.20)


def save_chart(fig, path: Path) -> None:
    try:
        fig.tight_layout()
        fig.savefig(path, dpi=200, bbox_inches="tight")
    finally:
        plt.close(fig)


def export_charts(cleaned: pd.DataFrame, chart_dir: Path) -> None:
    chart_dir.mkdir(parents=True, exist_ok=True)
    breakdowns = sales_breakdowns(cleaned)
    monthly_sales = breakdowns["monthly_sales"]
    weekday_sales = breakdowns["weekday_average"]

    fig, ax = plt.subplots(figsize=(10, 4))
    ax.set_title("Monthly Cafe Sales")
    ax.set_xlabel("Month")
    ax.set_ylabel("Sales Amount")
    if monthly_sales.empty:
        ax.text(
            0.5,
            0.5,
            "No dated sales available",
            ha="center",
            va="center",
            transform=ax.transAxes,
        )
    else:
        dates = monthly_sales.index.to_timestamp()
        ax.plot(dates, monthly_sales, marker="o")
        ax.tick_params(axis="x", labelrotation=45)
        ax.grid(axis="y", alpha=0.3)
    save_chart(fig, chart_dir / "monthly_sales.png")

    fig, ax = plt.subplots(figsize=(10, 4))
    draw_bars(
        ax, breakdowns["top_by_sales"], "Top 5 Cafe Items by Sales", "Sales Amount"
    )
    save_chart(fig, chart_dir / "top_items_by_sales.png")

    fig, ax = plt.subplots(figsize=(9, 4))
    draw_bars(
        ax,
        breakdowns["top_by_quantity"],
        "Top 5 Cafe Items by Recorded Quantity",
        "Units Sold",
        0,
    )
    save_chart(fig, chart_dir / "top_items_by_quantity.png")

    # Weekday sales
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.set_title("Average Daily Cafe Sales by Day of the Week")
    ax.set_ylabel("Average Daily Sales Amount")
    if weekday_sales.notna().any():
        bars = ax.bar(WEEKDAYS, weekday_sales.astype(float))
        labels = [f"{value:,.2f}" if pd.notna(value) else "" for value in weekday_sales]
        ax.bar_label(bars, labels=labels, padding=4)
        ax.margins(y=0.15)
    else:
        ax.text(
            0.5,
            0.5,
            "No dated sales available",
            ha="center",
            va="center",
            transform=ax.transAxes,
        )
    save_chart(fig, chart_dir / "weekday_sales.png")

    fig, (ax_payment, ax_location) = plt.subplots(1, 2, figsize=(13, 4))
    draw_bars(
        ax_payment,
        breakdowns["payment_sales"],
        "Sales by Payment Method",
        "Sales Amount",
    )
    draw_bars(
        ax_location, breakdowns["location_sales"], "Sales by Location", "Sales Amount"
    )
    save_chart(fig, chart_dir / "payment_and_location_sales.png")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "input", nargs="?", type=Path, default=Path("dirty_cafe_sales.csv")
    )
    parser.add_argument("-o", "--output-dir", type=Path)
    args = parser.parse_args()
    output_dir = args.output_dir or args.input.parent / "output"
    output_csv = output_dir / "clean_cafe_sales.csv"
    chart_dir = output_dir / "chart"

    try:
        if args.input.resolve() == output_csv.resolve():
            raise ValueError(
                "Choose an output folder that will not replace the input CSV."
            )
        raw = pd.read_csv(args.input, dtype="string", keep_default_na=False)

        cleaned = clean_sales(raw)
        output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output_dir) as staging_dir:
            staged_csv = Path(staging_dir) / output_csv.name
            staged_charts = Path(staging_dir) / "charts"
            cleaned.to_csv(staged_csv, index=False, date_format="%Y-%m-%d")
            export_charts(cleaned, staged_charts)

            chart_dir.mkdir(parents=True, exist_ok=True)
            for chart in staged_charts.glob("*.png"):
                chart.replace(chart_dir / chart.name)
            staged_csv.replace(output_csv)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error:{error}\n")


if __name__ == "__main__":
    main()
