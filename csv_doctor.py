#!/usr/bin/env python3
"""csv-doctor diagnoses a messy CSV file and prints a plain language report.

Diagnosis only in this module's core: read_file, analyze, and format_report
describe what is wrong. Cleaning lives in clean_rows and is wired into the
command line through --fix.
"""

import argparse
import codecs
import csv
import io
import re
import sys
from collections import Counter

NULL_SPELLINGS = ("NA", "N/A", "null", "NULL", "None", "none", "NaN", "nan", "-", "?")
DELIMITER_CANDIDATES = ",;\t|"

_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?$")


def value_type(value):
    """Rough type guess for one non empty cell value."""
    v = value.strip()
    if _INT_RE.match(v):
        return "integer"
    if _FLOAT_RE.match(v):
        return "number"
    if _DATE_RE.match(v):
        return "date"
    if v.lower() in ("true", "false", "yes", "no"):
        return "boolean"
    return "text"


def read_file(path):
    """Read a file and return (text, info) describing encoding findings."""
    with open(path, "rb") as handle:
        raw = handle.read()
    info = {"bom": None, "encoding": "utf-8", "decode_fallback": False}
    if raw.startswith(codecs.BOM_UTF8):
        info["bom"] = "UTF-8"
        info["encoding"] = "utf-8-sig"
        text = raw.decode("utf-8-sig")
    elif raw.startswith(codecs.BOM_UTF16_LE) or raw.startswith(codecs.BOM_UTF16_BE):
        info["bom"] = "UTF-16"
        info["encoding"] = "utf-16"
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
            info["encoding"] = "latin-1"
            info["decode_fallback"] = True
    return text, info


def line_ending_counts(text):
    crlf = text.count("\r\n")
    rest = text.replace("\r\n", "")
    return {"CRLF": crlf, "LF": rest.count("\n"), "CR": rest.count("\r")}


def detect_delimiter(text):
    sample = text[:8192]
    delimiter = None
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=DELIMITER_CANDIDATES)
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = None
    lines = text.splitlines()
    first_line = lines[0] if lines else ""
    if delimiter is None or (first_line and delimiter not in first_line):
        # The sniffer can be fooled by ragged rows. Fall back to whichever
        # candidate actually appears most often in the header line.
        counts = {d: first_line.count(d) for d in DELIMITER_CANDIDATES}
        best = max(counts, key=counts.get)
        delimiter = best if counts[best] > 0 else ","
    return delimiter


def analyze(text, info):
    """Return a findings dict describing every problem class we check."""
    findings = {"encoding": info}
    endings = line_ending_counts(text)
    findings["line_endings"] = endings
    findings["mixed_line_endings"] = sum(1 for v in endings.values() if v) > 1
    delimiter = detect_delimiter(text)
    findings["delimiter"] = delimiter

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    raw_rows = list(reader)
    findings["blank_lines"] = sum(1 for r in raw_rows if len(r) == 0)
    rows = [r for r in raw_rows if len(r) > 0]
    if not rows:
        findings["empty_file"] = True
        return findings
    findings["empty_file"] = False

    header = rows[0]
    data = rows[1:]
    findings["header"] = header
    findings["rows"] = data
    findings["row_count"] = len(data)
    findings["column_count"] = len(header)

    stripped_header = [h.strip() for h in header]
    findings["empty_headers"] = [i for i, h in enumerate(stripped_header) if h == ""]
    name_counts = Counter(h for h in stripped_header if h)
    findings["duplicate_headers"] = {h: c for h, c in name_counts.items() if c > 1}

    width = len(header)
    findings["ragged_short"] = [i + 2 for i, r in enumerate(data) if len(r) < width]
    findings["ragged_long"] = [i + 2 for i, r in enumerate(data) if len(r) > width]

    whitespace = sum(1 for h in header if h != h.strip())
    for r in data:
        whitespace += sum(1 for c in r if c != c.strip())
    findings["whitespace_cells"] = whitespace

    findings["empty_cells"] = sum(1 for r in data for c in r if c.strip() == "")
    nulls = Counter()
    for r in data:
        for c in r:
            if c.strip() in NULL_SPELLINGS:
                nulls[c.strip()] += 1
    findings["null_spellings"] = nulls

    mixed = {}
    for col in range(width):
        types = Counter()
        for r in data:
            if col < len(r):
                v = r[col].strip()
                if v and v not in NULL_SPELLINGS:
                    types[value_type(v)] += 1
        if len(types) > 1:
            name = stripped_header[col] or "column %d" % (col + 1)
            mixed[name] = dict(types)
    findings["mixed_type_columns"] = mixed

    row_counts = Counter(tuple(r) for r in data)
    findings["duplicate_row_copies"] = sum(c - 1 for c in row_counts.values() if c > 1)
    findings["duplicate_row_groups"] = sum(1 for c in row_counts.values() if c > 1)
    return findings


def problem_lines(findings):
    """Plain language list of every problem found, with counts."""
    lines = []
    info = findings["encoding"]
    if info["bom"]:
        lines.append("Byte order mark present: %s" % info["bom"])
    if info["decode_fallback"]:
        lines.append("File is not valid UTF-8; read as latin-1 so diagnosis could continue")
    if findings["mixed_line_endings"]:
        parts = ["%s %d" % (k, v) for k, v in findings["line_endings"].items() if v]
        lines.append("Mixed line endings: " + ", ".join(parts))
    if findings["empty_file"]:
        lines.append("File has no rows to read")
        return lines
    if findings["blank_lines"]:
        lines.append("Blank lines skipped: %d" % findings["blank_lines"])
    if findings["empty_headers"]:
        cols = ", ".join(str(i + 1) for i in findings["empty_headers"])
        lines.append("Empty header names at columns: %s" % cols)
    for name, count in findings["duplicate_headers"].items():
        lines.append('Duplicate header names: "%s" appears %d times' % (name, count))
    short = findings["ragged_short"]
    long_ = findings["ragged_long"]
    if short:
        lines.append(
            "Ragged rows: %d row(s) with too few fields (rows %s)"
            % (len(short), ", ".join(str(n) for n in short[:10]))
        )
    if long_:
        lines.append(
            "Ragged rows: %d row(s) with too many fields (rows %s)"
            % (len(long_), ", ".join(str(n) for n in long_[:10]))
        )
    if findings["whitespace_cells"]:
        lines.append(
            "Whitespace: %d cells have leading or trailing spaces" % findings["whitespace_cells"]
        )
    if findings["empty_cells"]:
        lines.append("Empty cells: %d" % findings["empty_cells"])
    if findings["null_spellings"]:
        parts = ['"%s" x%d' % (k, v) for k, v in sorted(findings["null_spellings"].items())]
        lines.append("Missing value spellings: " + ", ".join(parts))
    for name, types in findings["mixed_type_columns"].items():
        parts = ", ".join("%s %d" % (t, c) for t, c in sorted(types.items()))
        lines.append('Mixed value types in column "%s": %s' % (name, parts))
    if findings["duplicate_row_copies"]:
        lines.append(
            "Fully duplicate rows: %d extra copies across %d repeated rows"
            % (findings["duplicate_row_copies"], findings["duplicate_row_groups"])
        )
    return lines


def clean_rows(header, rows):
    """Return (new_header, new_rows, repairs) with structural repairs applied.

    Repairs: header cells trimmed, empty header names replaced with
    column_N, repeated header names made unique with a numeric suffix,
    short rows padded with empty fields, long rows truncated, and every
    data cell trimmed. Values themselves are never changed or invented,
    and duplicate rows are left in place.
    """
    repairs = Counter()
    new_header = []
    seen = Counter()
    for i, name in enumerate(header):
        h = name.strip()
        if h != name:
            repairs["Header cells trimmed"] += 1
        if not h:
            h = "column_%d" % (i + 1)
            repairs["Empty header names replaced"] += 1
        seen[h] += 1
        if seen[h] > 1:
            h = "%s_%d" % (h, seen[h])
            repairs["Duplicate header names made unique"] += 1
        new_header.append(h)

    width = len(new_header)
    new_rows = []
    for row in rows:
        fixed = list(row)
        if len(fixed) < width:
            fixed = fixed + [""] * (width - len(fixed))
            repairs["Ragged rows padded"] += 1
        elif len(fixed) > width:
            fixed = fixed[:width]
            repairs["Ragged rows truncated"] += 1
        trimmed = [c.strip() for c in fixed]
        repairs["Cells trimmed"] += sum(1 for a, b in zip(fixed, trimmed) if a != b)
        new_rows.append(trimmed)
    return new_header, new_rows, repairs


def write_cleaned(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter=",", lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def format_report(findings, source_name, repairs=None):
    lines = ["CSV health report for %s" % source_name]
    if findings["empty_file"]:
        lines.append("The file has no rows.")
    else:
        lines.append(
            "Data rows: %d, columns: %d" % (findings["row_count"], findings["column_count"])
        )
    delimiter = findings["delimiter"]
    shown = {"\t": "tab"}.get(delimiter, delimiter)
    lines.append('Delimiter detected: "%s"' % shown)
    info = findings["encoding"]
    bom_text = info["bom"] if info["bom"] else "no byte order mark"
    lines.append("Encoding: %s, %s" % (info["encoding"], bom_text))
    endings = ", ".join("%s %d" % (k, v) for k, v in findings["line_endings"].items() if v)
    lines.append("Line endings: %s" % (endings or "none"))
    lines.append("")
    problems = problem_lines(findings)
    if problems:
        lines.append("Problems found:")
        lines.extend("- " + p for p in problems)
    else:
        lines.append("No problems found.")
    if repairs is not None:
        lines.append("")
        if repairs:
            lines.append("Repairs made:")
            lines.extend("- %s: %d" % (k, v) for k, v in repairs.items() if v)
        else:
            lines.append("No repairs were needed.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="csv_doctor",
        description="Diagnose a messy CSV file and print a plain language health report.",
    )
    parser.add_argument("input", help="Path to the CSV file to diagnose")
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print the health report (the diagnosis is printed either way)",
    )
    parser.add_argument(
        "--fix",
        metavar="OUTPUT",
        help="Write a cleaned copy of the file to OUTPUT and list every repair in the report",
    )
    args = parser.parse_args(argv)

    text, info = read_file(args.input)
    findings = analyze(text, info)
    repairs = None
    if args.fix:
        if findings["empty_file"]:
            print("Nothing to fix: the file has no rows.", file=sys.stderr)
            return 1
        repairs = Counter()
        if info["bom"]:
            repairs["Byte order mark removed"] += 1
        if findings["delimiter"] != ",":
            repairs["Delimiter normalized to comma"] += 1
        endings = findings["line_endings"]
        if endings["CRLF"] or endings["CR"]:
            repairs["Line endings normalized to LF"] += 1
        new_header, new_rows, row_repairs = clean_rows(findings["header"], findings["rows"])
        repairs.update(row_repairs)
        write_cleaned(args.fix, new_header, new_rows)
    print(format_report(findings, args.input, repairs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
