"""Read CSV / XLSX bytes into a list of row dicts.

No type inference beyond what the source format provides — CSV values
arrive as strings; XLSX values keep openpyxl's native types (int, float,
datetime, str). The mapping layer is responsible for any further coercion.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ParsedTable:
    file: str          # the basename used as the mapping key
    sheet: str | None  # XLSX sheet name, None for CSV
    columns: list[str]
    rows: list[dict[str, object]]


def parse_csv(name: str, data: bytes) -> list[ParsedTable]:
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    columns = list(reader.fieldnames or [])
    rows = [dict(r) for r in reader]
    return [ParsedTable(file=Path(name).name, sheet=None, columns=columns, rows=rows)]


def parse_xlsx(name: str, data: bytes) -> list[ParsedTable]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out: list[ParsedTable] = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        iterator = ws.iter_rows(values_only=True)
        try:
            header = list(next(iterator))
        except StopIteration:
            continue
        columns = [str(c) if c is not None else "" for c in header]
        rows: list[dict[str, object]] = []
        for raw in iterator:
            if all(v is None for v in raw):
                continue
            row: dict[str, object] = {}
            for col, val in zip(columns, raw):
                if col:
                    row[col] = val
            rows.append(row)
        out.append(ParsedTable(file=Path(name).name, sheet=sheet_name, columns=columns, rows=rows))
    wb.close()
    return out


def parse_table_bytes(name: str, data: bytes) -> list[ParsedTable]:
    suffix = Path(name).suffix.lower()
    if suffix == ".csv":
        return parse_csv(name, data)
    if suffix in {".xlsx", ".xlsm"}:
        return parse_xlsx(name, data)
    raise ValueError(f"Unsupported tabular file extension: {suffix!r} ({name})")


def parse_table_path(path: Path) -> list[ParsedTable]:
    return parse_table_bytes(path.name, path.read_bytes())
