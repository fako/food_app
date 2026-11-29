from diary.models import Section


class SectionConverter:
    regex = "|".join(section.value for section in Section)

    def to_python(self, value: str) -> Section:
        return Section(value)

    def to_url(self, value: Section | str) -> str:
        return value.value if isinstance(value, Section) else value
