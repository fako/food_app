from datetime import date


class DayConverter:
    """
    URL converter for ISO days: /diary/2026-11-28/
    """
    regex = r"\d{4}-\d{2}-\d{2}"

    def to_python(self, value: str) -> date:
        try:
            return date.fromisoformat(value)
        except ValueError as error:
            # Django turns a ValueError from to_python into "no match", so an invalid date is a 404
            raise ValueError(str(error)) from error

    def to_url(self, value: date | str) -> str:
        return value.isoformat() if isinstance(value, date) else value
