"""
The weight graph: a series that always ends today, rendered as inline SVG by weights/chart.htmx.

Missing days take the last known weight, so a day or even weeks without a log read as "remained the same".
Short periods show daily points, longer periods weekly averages.
"""
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class Period:
    key: str
    label: str
    days: int


PERIODS = [
    Period("7d", "7 days", 7),
    Period("30d", "30 days", 30),
    Period("60d", "60 days", 60),
    Period("90d", "90 days", 90),
    Period("6m", "6 months", 182),
    Period("1y", "1 year", 365),
]
PERIODS_BY_KEY = {period.key: period for period in PERIODS}
DEFAULT_PERIOD = "30d"
DAILY_MAX_DAYS = 30  # periods up to this length get a point per day, longer ones a point per week


def get_period(key: str | None) -> Period:
    return PERIODS_BY_KEY.get(key or "", PERIODS_BY_KEY[DEFAULT_PERIOD])


@dataclass(frozen=True)
class SeriesPoint:
    start: date  # the day, or the first day of the week
    end: date
    value: float | None  # None before the first weight was ever logged
    is_measured: bool  # whether a weight was logged on this day or in this week


def daily_series(logs: dict[date, float], start: date, end: date, last_known: float | None) -> list[SeriesPoint]:
    """
    A point per day from start to end. Days without a log take the last known weight.
    """
    points = []
    current = start
    value = last_known
    while current <= end:
        measured = current in logs
        if measured:
            value = logs[current]
        points.append(SeriesPoint(start=current, end=current, value=value, is_measured=measured))
        current += timedelta(days=1)
    return points


def weekly_series(daily: list[SeriesPoint]) -> list[SeriesPoint]:
    """
    Averages of seven days, aligned so that the last week ends on the last day. A first partial week is kept.
    """
    weeks = []
    end_index = len(daily)
    while end_index > 0:
        chunk = daily[max(0, end_index - 7):end_index]
        values = [point.value for point in chunk if point.value is not None]
        weeks.append(SeriesPoint(
            start=chunk[0].start,
            end=chunk[-1].end,
            value=sum(values) / len(values) if values else None,
            is_measured=any(point.is_measured for point in chunk),
        ))
        end_index -= 7
    weeks.reverse()
    return weeks


@dataclass
class ChartPoint:
    x: float
    y: float
    value: float
    label: str
    is_measured: bool


@dataclass
class WeightChart:
    period: Period
    is_weekly: bool
    width: int = 360
    height: int = 200
    points: list[ChartPoint] = field(default_factory=list)
    line_path: str = ""
    area_path: str = ""
    y_ticks: list[tuple[float, str]] = field(default_factory=list)  # (y, label)
    x_ticks: list[tuple[float, str]] = field(default_factory=list)  # (x, label)
    latest: float | None = None
    change: float | None = None

    # Plot area inside the SVG
    left: int = 40
    right: int = 10
    top: int = 12
    bottom: int = 26

    @property
    def plot_bottom(self) -> int:
        return self.height - self.bottom

    @property
    def plot_right(self) -> int:
        return self.width - self.right


def nice_bounds(minimum: float, maximum: float) -> tuple[float, float, float]:
    """
    Axis bounds around the values with some room, and a tick step, in round numbers.
    """
    spread = maximum - minimum
    padding = max(0.5, spread * 0.15)
    low, high = minimum - padding, maximum + padding
    raw_step = (high - low) / 4
    magnitude = 10 ** math.floor(math.log10(raw_step))
    step = next(candidate * magnitude for candidate in (1, 2, 2.5, 5, 10) if candidate * magnitude >= raw_step)
    return math.floor(low / step) * step, math.ceil(high / step) * step, step


def format_tick(value: float, step: float) -> str:
    return f"{value:.0f}" if step >= 1 else f"{value:.1f}"


def build_chart(logs: dict[date, Decimal | float], last_known: Decimal | float | None, period: Period,
                end: date) -> WeightChart | None:
    """
    The chart for the period ending on end, from the logs in that period and the last weight before it.
    Returns None when there is nothing to show.
    """
    start = end - timedelta(days=period.days - 1)
    float_logs = {day: float(weight) for day, weight in logs.items()}
    daily = daily_series(float_logs, start, end, float(last_known) if last_known is not None else None)
    is_weekly = period.days > DAILY_MAX_DAYS
    series = weekly_series(daily) if is_weekly else daily
    if all(point.value is None for point in series):
        return None

    chart = WeightChart(period=period, is_weekly=is_weekly)
    values = [point.value for point in series if point.value is not None]
    low, high, step = nice_bounds(min(values), max(values))
    plot_width = chart.plot_right - chart.left
    plot_height = chart.plot_bottom - chart.top

    def x_for(index: int) -> float:
        if len(series) == 1:
            return chart.left + plot_width / 2
        return round(chart.left + index * plot_width / (len(series) - 1), 2)

    def y_for(value: float) -> float:
        return round(chart.plot_bottom - (value - low) / (high - low) * plot_height, 2)

    for index, point in enumerate(series):
        if point.value is None:
            continue
        label = f"{point.start:%d %b}" if not is_weekly else f"week of {point.start:%d %b}"
        chart.points.append(ChartPoint(
            x=x_for(index), y=y_for(point.value), value=round(point.value, 1), label=label,
            is_measured=point.is_measured,
        ))

    coordinates = [f"{point.x},{point.y}" for point in chart.points]
    chart.line_path = "M" + " L".join(coordinates)
    first, last = chart.points[0], chart.points[-1]
    chart.area_path = f"{chart.line_path} L{last.x},{chart.plot_bottom} L{first.x},{chart.plot_bottom} Z"

    tick = low
    while tick <= high + step / 2:
        chart.y_ticks.append((y_for(tick), format_tick(tick, step)))
        tick += step

    label_count = 7 if period.days == 7 else 5
    every = max(1, math.ceil(len(series) / label_count))
    for index in range(len(series) - 1, -1, -every):  # anchored on today, so the last label is always shown
        point = series[index]
        label = f"{point.start:%a}" if period.days == 7 else f"{point.start:%-d %b}"
        chart.x_ticks.append((x_for(index), label))
    chart.x_ticks.reverse()

    chart.latest = round(values[-1], 1)
    chart.change = round(values[-1] - values[0], 1) if len(values) > 1 else None
    return chart
