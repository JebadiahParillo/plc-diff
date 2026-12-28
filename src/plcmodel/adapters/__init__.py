"""One adapter per export format. Each strips its own format's noise."""
from pathlib import Path

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, parse


class LoadError(Exception):
    """An export could not be read safely."""


def read_xml(path: Path, name: str):
    """Parse XML safely; None if the file isn't XML at all."""
    try:
        return parse(path).getroot()
    except DefusedXmlException as e:
        raise LoadError(f"{name}: refused unsafe XML ({type(e).__name__})") from e
    except (ParseError, ValueError, LookupError):  # the last two: an unknown encoding
        return None


from plcmodel.adapters import l5x, plcopen, tia, tia_report  # noqa: E402

ADAPTERS = [plcopen, tia, tia_report, l5x]
