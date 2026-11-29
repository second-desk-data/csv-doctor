# csv-doctor

csv-doctor looks at a messy CSV file, tells you in plain language what is wrong with it, and can write a cleaned copy. It runs on Python 3 and uses only the standard library, so there is nothing to install.

## What it checks

- Delimiter detection, so a file split by semicolons or tabs is read the way it was written
- Encoding problems, including a byte order mark at the start of the file and bytes that are not valid UTF-8
- Mixed line endings, where some rows end with CRLF and others end with LF or CR
- Ragged rows that have fewer or more fields than the header
- Header names that are empty or repeated
- Columns whose values mix types, for example numbers in one row and words in the next
- Common spellings of missing values, such as NA, N/A, null, None, NaN, a dash, or a question mark
- Leading and trailing whitespace inside cells
- Fully duplicate rows

## What fix mode repairs

- Writes one consistent delimiter (comma) and one consistent line ending (LF)
- Removes a byte order mark
- Trims leading and trailing whitespace from every cell, header included
- Pads short rows with empty fields and truncates long rows to the header width
- Replaces empty header names with column_1, column_2, and so on
- Makes repeated header names unique by adding a number, so name, name becomes name, name_2

Every repair is counted and listed in the report. Fix mode never guesses at data. It does not merge columns, invent values, or delete duplicate rows. Duplicates are reported so you can decide what to do with them.

## Usage

Diagnose a file and print the report:

```
python3 csv_doctor.py messy.csv --report
```

Write a cleaned copy as well:

```
python3 csv_doctor.py messy.csv --report --fix cleaned.csv
```

Running with no options prints the diagnosis on its own.

## Example

Before, a small export with a semicolon delimiter, a repeated header, stray spaces, a ragged row, and a missing value spelled two ways:

```
name;name; city 
Alice Smith;Alice Smith; Springfield
Bob Jones;;NA
Carol Diaz;Carol Diaz
Dan Ortiz;Dan Ortiz; Shelbyville;extra
```

The report says:

```
CSV health report for messy.csv
Data rows: 4, columns: 3
Delimiter detected: ";"
Encoding: utf-8, no byte order mark
Line endings: LF 5

Problems found:
- Duplicate header names: "name" appears 2 times
- Ragged rows: 1 row(s) with too few fields (rows 4)
- Ragged rows: 1 row(s) with too many fields (rows 5)
- Whitespace: 3 cells have leading or trailing spaces
- Empty cells: 1
- Missing value spellings: "NA" x1

Repairs made:
- Delimiter normalized to comma: 1
- Duplicate header names made unique: 1
- Header cells trimmed: 1
- Cells trimmed: 2
- Ragged rows padded: 1
- Ragged rows truncated: 1
```

After, cleaned.csv:

```
name,name_2,city
Alice Smith,Alice Smith,Springfield
Bob Jones,,NA
Carol Diaz,Carol Diaz,
Dan Ortiz,Dan Ortiz,Shelbyville
```

## Limits, stated honestly

- Delimiter detection reads the first part of the file and uses the csv module sniffer, with a fallback that counts candidate delimiters in the header line. A very small or very unusual file can still fool it, and the final fallback is comma.
- Type checks are a rough guide. A column of ZIP codes can look numeric, a column of yes and no answers is reported as boolean, and dates are only recognized in year month day order. Mixed type warnings are worth a look, not a verdict.
- Missing value spellings are matched from a fixed list. A spelling the list does not know will be treated as real data.
- A file that is not valid UTF-8 and has no byte order mark is read as latin-1 so the diagnosis can continue. The report says when that happens. The cleaned copy is written as UTF-8, which can change how accented characters were stored in the original.
- Fix mode repairs structure only. It will not fix a value that was typed wrong, and it keeps duplicate rows in place.

## Tests

```
python3 -m unittest discover -s tests
```

## License

MIT. See LICENSE.
