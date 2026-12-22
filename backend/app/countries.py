"""ISO 3166-1 countries with the same names and order the Django version served."""
import json
from pathlib import Path

COUNTRY_LIST: list[tuple[str, str]] = [
    (code, name) for code, name in json.loads(
        (Path(__file__).parent / "data" / "countries.json").read_text(encoding="utf-8"))
]
COUNTRIES: dict[str, str] = dict(COUNTRY_LIST)
CODES = sorted(COUNTRIES)
