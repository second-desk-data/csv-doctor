import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import csv_doctor


def diagnose(text):
    info = {"bom": None, "encoding": "utf-8", "decode_fallback": False}
    return csv_doctor.analyze(text, info)


class EncodingTests(unittest.TestCase):
    def test_utf8_bom_detected_and_stripped(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as fh:
            fh.write(b"\xef\xbb\xbfname,city\nAlice,Springfield\n")
            path = fh.name
        try:
            text, info = csv_doctor.read_file(path)
        finally:
            os.unlink(path)
        self.assertEqual(info["bom"], "UTF-8")
        self.assertEqual(info["encoding"], "utf-8-sig")
        self.assertTrue(text.startswith("name"))
        findings = csv_doctor.analyze(text, info)
        self.assertEqual(findings["header"], ["name", "city"])

    def test_invalid_utf8_falls_back_to_latin1(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as fh:
            fh.write(b"name,city\nRen\xe9e,Montr\xe9al\n")
            path = fh.name
        try:
            text, info = csv_doctor.read_file(path)
        finally:
            os.unlink(path)
        self.assertTrue(info["decode_fallback"])
        self.assertEqual(info["encoding"], "latin-1")
        findings = csv_doctor.analyze(text, info)
        self.assertEqual(findings["row_count"], 1)


class StructureTests(unittest.TestCase):
    def test_mixed_line_endings(self):
        findings = diagnose("a,b\r\n1,2\n3,4\r5,6\n")
        self.assertTrue(findings["mixed_line_endings"])
        self.assertEqual(findings["line_endings"]["CRLF"], 1)
        self.assertEqual(findings["line_endings"]["CR"], 1)

    def test_consistent_line_endings_not_flagged(self):
        findings = diagnose("a,b\n1,2\n3,4\n")
        self.assertFalse(findings["mixed_line_endings"])

    def test_semicolon_delimiter_detected(self):
        findings = diagnose("name;city;zip\nAlice;Springfield;01101\n")
        self.assertEqual(findings["delimiter"], ";")
        self.assertEqual(findings["column_count"], 3)

    def test_tab_delimiter_detected(self):
        findings = diagnose("name\tcity\tzip\nAlice\tSpringfield\t01101\n")
        self.assertEqual(findings["delimiter"], "\t")

    def test_ragged_rows(self):
        findings = diagnose("a,b,c\n1,2\n3,4,5,6\n7,8,9\n")
        self.assertEqual(findings["ragged_short"], [2])
        self.assertEqual(findings["ragged_long"], [3])

    def test_duplicate_and_empty_headers(self):
        findings = diagnose("name,,name,city\nAlice,x,Alice,Springfield\n")
        self.assertEqual(findings["empty_headers"], [1])
        self.assertEqual(findings["duplicate_headers"], {"name": 2})


class ValueTests(unittest.TestCase):
    def test_mixed_types_in_column(self):
        findings = diagnose("id,score\n1,10\n2,twenty\n3,30\n")
        self.assertIn("score", findings["mixed_type_columns"])
        self.assertNotIn("id", findings["mixed_type_columns"])

    def test_consistent_types_not_flagged(self):
        findings = diagnose("id,score\n1,10\n2,20\n")
        self.assertEqual(findings["mixed_type_columns"], {})

    def test_null_spellings_counted(self):
        findings = diagnose("a,b\nNA,null\nN/A,-\nreal,values\n")
        self.assertEqual(findings["null_spellings"]["NA"], 1)
        self.assertEqual(findings["null_spellings"]["null"], 1)
        self.assertEqual(findings["null_spellings"]["N/A"], 1)
        self.assertEqual(findings["null_spellings"]["-"], 1)

    def test_empty_cells_counted_separately(self):
        findings = diagnose("a,b\n,x\n1,\n")
        self.assertEqual(findings["empty_cells"], 2)
        self.assertEqual(dict(findings["null_spellings"]), {})

    def test_whitespace_cells_counted(self):
        findings = diagnose("a, b\n1, 2\n3,4 \n")
        self.assertEqual(findings["whitespace_cells"], 3)

    def test_duplicate_rows_counted(self):
        findings = diagnose("a,b\n1,2\n1,2\n1,2\n3,4\n")
        self.assertEqual(findings["duplicate_row_copies"], 2)
        self.assertEqual(findings["duplicate_row_groups"], 1)

    def test_clean_file_has_no_problems(self):
        info = {"bom": None, "encoding": "utf-8", "decode_fallback": False}
        findings = csv_doctor.analyze("a,b\n1,2\n3,4\n", info)
        self.assertEqual(csv_doctor.problem_lines(findings), [])


class FixTests(unittest.TestCase):
    def test_clean_rows_repairs(self):
        header = ["name", "", "name", " city "]
        rows = [
            [" Alice ", "x", "Alice", "Springfield"],
            ["Bob", "y"],
            ["Carol", "z", "Carol", "Shelbyville", "extra"],
        ]
        new_header, new_rows, repairs = csv_doctor.clean_rows(header, rows)
        self.assertEqual(new_header, ["name", "column_2", "name_2", "city"])
        self.assertEqual(new_rows[0], ["Alice", "x", "Alice", "Springfield"])
        self.assertEqual(new_rows[1], ["Bob", "y", "", ""])
        self.assertEqual(new_rows[2], ["Carol", "z", "Carol", "Shelbyville"])
        self.assertEqual(repairs["Header cells trimmed"], 1)
        self.assertEqual(repairs["Empty header names replaced"], 1)
        self.assertEqual(repairs["Duplicate header names made unique"], 1)
        self.assertEqual(repairs["Ragged rows padded"], 1)
        self.assertEqual(repairs["Ragged rows truncated"], 1)
        self.assertEqual(repairs["Cells trimmed"], 1)

    def test_cli_fix_writes_cleaned_file(self):
        messy = "name;name; city \nAlice;Alice; Springfield\nBob;;NA\nCarol;Carol\n"
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "messy.csv")
            out = os.path.join(tmp, "cleaned.csv")
            with open(src, "w", encoding="utf-8", newline="") as fh:
                fh.write(messy)
            code = csv_doctor.main([src, "--report", "--fix", out])
            self.assertEqual(code, 0)
            with open(out, encoding="utf-8", newline="") as fh:
                cleaned = fh.read()
        self.assertEqual(
            cleaned,
            "name,name_2,city\n"
            "Alice,Alice,Springfield\n"
            "Bob,,NA\n"
            "Carol,Carol,\n",
        )

    def test_cli_diagnosis_only_creates_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "ok.csv")
            with open(src, "w", encoding="utf-8", newline="") as fh:
                fh.write("a,b\n1,2\n")
            code = csv_doctor.main([src, "--report"])
            self.assertEqual(code, 0)
            self.assertEqual(os.listdir(tmp), ["ok.csv"])


if __name__ == "__main__":
    unittest.main()
