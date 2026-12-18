"""Read the Lean-to-AnTT name tables of Rattle's Mathlib translation.

``antt/mathlib/names/<Area>.tsv`` has one row per declaration.  A line
``# M`` names the AnTT module ``mathlib.M`` of the rows below it; a row has
Lean's name, the AnTT name, optionally the name inside that module, and
optionally the translator's name.  Rows without a Lean name (notation, or
names made by the translation) are skipped.  Only the per-area tables are
read: the other files in ``names/`` (``aliases.tsv``, ``instances.tsv``, ...)
have other layouts and purposes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

#: Tables in ``names/`` that are not per-area declaration tables.
_OTHER_TABLES = {
    "aliases",
    "fields",
    "instances",
    "defaults",
    "levels",
    "open",
    "Unwritten",
    "casts",
    "labels",
    "noinst",
    "spelling",
    "unfold",
    "notation",
}


@dataclass(frozen=True)
class NameRow:
    lean: str
    antt: str
    module: str
    table: str
    added_by_hand: bool


def read_name_tables(names_dir: str | Path, package: str = "mathlib") -> list[NameRow]:
    names_dir = Path(names_dir)
    tables = sorted(p for p in names_dir.glob("*.tsv") if p.stem not in _OTHER_TABLES)
    if not tables:
        raise FileNotFoundError(f"no name tables in {names_dir}")
    rows: list[NameRow] = []
    for table in tables:
        module = package
        hand = table.stem == "added"
        for line in table.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            if line.startswith("# "):
                module = f"{package}.{line[2:].strip()}"
                continue
            cols = line.split("\t")
            if cols[0] == "lean" or not cols[0] or len(cols) < 2:
                continue
            antt = cols[2] if len(cols) > 2 and cols[2] else cols[1]
            rows.append(NameRow(cols[0], antt, module, re.sub(r"-\d+$", "", table.stem), hand))
    return rows


def antt_node_id(row: NameRow, file_modules: set[str]) -> str:
    """The id that :func:`~proofscope.ingest.antt_source.ingest_antt_source` gives this row's declaration.

    A table's ``# M`` line may run into a ``mod … where`` block (``mathlib.X.Y.Block``),
    and the AnTT name already starts with the block's name, so the id is the
    *file* module followed by the AnTT name.
    """
    parts = row.module.split(".")
    for end in range(len(parts), 0, -1):
        candidate = ".".join(parts[:end])
        if candidate in file_modules:
            return f"{candidate}.{row.antt}"
    return f"{row.module}.{row.antt}"
