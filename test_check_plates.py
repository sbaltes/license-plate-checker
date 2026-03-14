"""Tests for check_plates.py — pure function and CLI tests (no browser)."""

import csv
import sys

import pytest

from check_plates import (
    CSV_FIELDNAMES,
    MAX_CONSECUTIVE_ERRORS,
    MAX_RECOVERY_ATTEMPTS,
    RECOVERY_WAIT,
    district_label,
    generate_combinations,
    parse_args,
    parse_letters,
    parse_numbers,
    print_summary,
    resolve_oe,
    write_csv,
)


# --- resolve_oe ---

def test_resolve_oe_known_district():
    assert resolve_oe("MTK", None) == "00.00.06.436000"
    assert resolve_oe("F", None) == "00.00.06.412000"


def test_resolve_oe_raw_code():
    assert resolve_oe("MTK", "00.00.06.999") == "00.00.06.999"


def test_resolve_oe_default():
    assert resolve_oe(None, None) == "00.00.06.436000"


def test_resolve_oe_case_insensitive():
    assert resolve_oe("mtk", None) == resolve_oe("MTK", None)


def test_resolve_oe_unknown_district():
    assert resolve_oe("UNKNOWN", None) == "UNKNOWN"


# --- district_label ---

def test_district_label_known():
    assert district_label("00.00.06.436000") == "MTK (Main-Taunus-Kreis)"


def test_district_label_unknown():
    assert district_label("00.00.06.999") == "00.00.06.999"


# --- parse_letters ---

def test_parse_letters():
    assert parse_letters("AB, cd ,XY") == ["AB", "CD", "XY"]


def test_parse_letters_single():
    assert parse_letters("A") == ["A"]


def test_parse_letters_filters_empty():
    assert parse_letters("A,,B, ,C") == ["A", "B", "C"]


# --- parse_numbers ---

def test_parse_numbers_range():
    assert parse_numbers("1-5") == [1, 2, 3, 4, 5]


def test_parse_numbers_mixed():
    assert parse_numbers("1,5,10-12") == [1, 5, 10, 11, 12]


def test_parse_numbers_single():
    assert parse_numbers("42") == [42]


def test_parse_numbers_dedup():
    assert parse_numbers("1-3,2-4") == [1, 2, 3, 4]


# --- generate_combinations ---

def test_generate_combinations():
    result = generate_combinations(["A", "B"], [1, 2])
    assert len(result) == 4
    assert ("A", 1) in result
    assert ("A", 2) in result
    assert ("B", 1) in result
    assert ("B", 2) in result


def test_generate_combinations_empty():
    assert generate_combinations([], [1, 2]) == []
    assert generate_combinations(["A"], []) == []


# --- parse_args ---

def test_parse_args_defaults(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["check_plates.py", "--letters", "X", "--numbers", "1"])
    args = parse_args()
    assert args.district == "MTK"
    assert args.oe is None


def test_parse_args_district(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["check_plates.py", "--district", "F", "--letters", "X", "--numbers", "1"])
    args = parse_args()
    assert args.district == "F"


def test_parse_args_oe_override(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["check_plates.py", "--oe", "00.00.06.999", "--letters", "X", "--numbers", "1"])
    args = parse_args()
    assert args.oe == "00.00.06.999"


def test_parse_args_headed(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["check_plates.py", "--letters", "X", "--numbers", "1", "--headed"])
    args = parse_args()
    assert args.headed is True


def test_parse_args_headed_default_false(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["check_plates.py", "--letters", "X", "--numbers", "1"])
    args = parse_args()
    assert args.headed is False


# --- write_csv ---

def test_write_csv(tmp_path):
    results = [
        {"plate": "MTK-AB 1", "district": "MTK", "letters": "AB", "number": 1, "status": "AVAILABLE"},
        {"plate": "MTK-AB 2", "district": "MTK", "letters": "AB", "number": 2, "status": "TAKEN"},
    ]
    path = str(tmp_path / "out.csv")
    write_csv(results, path)

    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)

    assert fieldnames == ["plate", "district", "letters", "number", "status"]
    assert len(rows) == 2
    assert rows[0]["plate"] == "MTK-AB 1"
    assert rows[0]["status"] == "AVAILABLE"
    assert rows[1]["status"] == "TAKEN"


# --- print_summary ---

def test_print_summary(capsys):
    results = [
        {"plate": "MTK-AB 1", "status": "AVAILABLE"},
        {"plate": "MTK-AB 2", "status": "TAKEN"},
        {"plate": "MTK-AB 3", "status": "AVAILABLE"},
        {"plate": "MTK-AB 4", "status": "ERROR"},
    ]
    print_summary(results)
    output = capsys.readouterr().out

    assert "MTK-AB 1" in output
    assert "MTK-AB 3" in output
    assert "MTK-AB 2" not in output  # taken plates not listed
    assert "Available:     2" in output
    assert "Taken:         1" in output
    assert "Errors:        1" in output
    assert "Total checked: 4" in output


def test_print_summary_none_available(capsys):
    results = [
        {"plate": "MTK-AB 1", "status": "TAKEN"},
        {"plate": "MTK-AB 2", "status": "TAKEN"},
    ]
    print_summary(results)
    output = capsys.readouterr().out

    assert "Available:     0" in output
    assert "Available plates:" not in output
    assert "Errors" not in output


def test_print_summary_all_available(capsys):
    results = [
        {"plate": "MTK-AB 1", "status": "AVAILABLE"},
    ]
    print_summary(results)
    output = capsys.readouterr().out

    assert "Available:     1" in output
    assert "MTK-AB 1" in output
    assert "Errors" not in output


# --- recovery constants ---

def test_recovery_constants():
    assert MAX_CONSECUTIVE_ERRORS >= 2
    assert MAX_RECOVERY_ATTEMPTS >= 1
    assert RECOVERY_WAIT > 0


# --- CSV fieldnames ---

def test_csv_fieldnames_match_write_csv(tmp_path):
    """Ensure the shared CSV_FIELDNAMES constant matches what write_csv produces."""
    results = [{"plate": "X-A 1", "district": "X", "letters": "A", "number": 1, "status": "TAKEN"}]
    path = str(tmp_path / "out.csv")
    write_csv(results, path)

    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == CSV_FIELDNAMES


# --- incremental CSV writing (simulated, no browser) ---

def test_incremental_csv_write(tmp_path):
    """Simulate what check_all does: open CSV, write header, append rows, flush."""
    path = str(tmp_path / "incremental.csv")
    results = [
        {"plate": "MTK-AB 1", "district": "MTK", "letters": "AB", "number": 1, "status": "AVAILABLE"},
        {"plate": "MTK-AB 2", "district": "MTK", "letters": "AB", "number": 2, "status": "TAKEN"},
        {"plate": "MTK-AB 3", "district": "MTK", "letters": "AB", "number": 3, "status": "ERROR"},
    ]

    f = open(path, "w", newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES)
    writer.writeheader()
    f.flush()

    for result in results:
        writer.writerow(result)
        f.flush()

    f.close()

    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 3
    assert rows[0]["status"] == "AVAILABLE"
    assert rows[2]["status"] == "ERROR"


def test_incremental_csv_partial_survives(tmp_path):
    """Simulate a crash after 2 of 3 rows — the file has 2 valid rows."""
    path = str(tmp_path / "partial.csv")
    results = [
        {"plate": "MTK-AB 1", "district": "MTK", "letters": "AB", "number": 1, "status": "AVAILABLE"},
        {"plate": "MTK-AB 2", "district": "MTK", "letters": "AB", "number": 2, "status": "TAKEN"},
    ]

    f = open(path, "w", newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES)
    writer.writeheader()
    f.flush()

    for result in results:
        writer.writerow(result)
        f.flush()
    # Simulate crash — don't write 3rd row, just close
    f.close()

    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 2
    assert rows[0]["plate"] == "MTK-AB 1"
    assert rows[1]["plate"] == "MTK-AB 2"
