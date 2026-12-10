"""Office assistant: turns a request in plain language into a real document or spreadsheet."""
from .spec import SpecError, validate
from .odf import write_odt, write_ods

__all__ = ["SpecError", "validate", "write_odt", "write_ods"]
