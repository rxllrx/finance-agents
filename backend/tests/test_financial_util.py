"""Tests the shared financial utilities using only synthetic data, without calling SEC or reading env configuration."""

from copy import deepcopy
from datetime import date, timedelta

import pytest

from app.services.financial.util import (
    add_source_fields,
    deduplicate_records,
    get_central_index_key_for_url,
    get_us_dollar_records,
    is_quarter_record,
    is_valid_financial_record,
    sort_records_by_end,
)

REVENUE_TAG = "RevenueFromContractWithCustomerExcludingAssessedTax"
NET_INCOME_TAG = "NetIncomeLoss"


def _record(**changes):
    """Creates an independent record each time; override fields to build different scenarios."""
    record = {
        "start": "2026-01-01",
        "end": "2026-03-31",
        "val": 100,
        "filed": "2026-04-29",
        "accn": "0001193125-26-191507",
    }
    record.update(changes)
    return record


def test_get_us_dollar_records_selects_tag_and_handles_bad_structure():
    """Reads only the USD list of the given metric; returns an empty list for missing fields or a wrong structure."""
    revenue = [_record(val=100)]
    net_income = [_record(val=20)]
    data = {
        "facts": {
            "us-gaap": {
                REVENUE_TAG: {"units": {"USD": revenue}},
                NET_INCOME_TAG: {"units": {"USD": net_income}},
            }
        }
    }
    original = deepcopy(data)

    assert get_us_dollar_records(data, REVENUE_TAG) == revenue
    assert get_us_dollar_records(data, NET_INCOME_TAG) == net_income
    assert get_us_dollar_records(data, "MissingTag") == []
    assert data == original

    # Break only one level at a time so the other metric's records are never mistaken for fallback data.
    paths = [
        ("facts",),
        ("facts", "us-gaap"),
        ("facts", "us-gaap", REVENUE_TAG),
        ("facts", "us-gaap", REVENUE_TAG, "units"),
        ("facts", "us-gaap", REVENUE_TAG, "units", "USD"),
    ]
    for path in paths:
        for bad_value in (None, [], "wrong type", 123):
            malformed = deepcopy(data)
            container = malformed
            for key in path[:-1]:
                container = container[key]
            container[path[-1]] = bad_value
            assert get_us_dollar_records(malformed, REVENUE_TAG) == []
            del container[path[-1]]
            assert get_us_dollar_records(malformed, REVENUE_TAG) == []

    assert get_us_dollar_records(None, REVENUE_TAG) == []
    data["facts"]["us-gaap"][REVENUE_TAG]["units"] = {"EUR": revenue}
    assert get_us_dollar_records(data, REVENUE_TAG) == []


@pytest.mark.parametrize(
    ("raw_central_index_key", "expected"),
    [
        (789019, "789019"),
        ("0000789019", "789019"),
        ("  789019  ", "789019"),
        ("0000", None),
        (-1, None),
        (True, None),
        (789019.0, None),
        ("７８９０１９", None),
        ("12345678901", None),
        (None, None),
    ],
)
def test_get_central_index_key_for_url_normalizes_valid_identifiers(raw_central_index_key, expected):
    """The CIK loses leading zeros; zero, overly long, non-ASCII digits and wrong types are invalid."""
    data = {"cik": raw_central_index_key}
    original = deepcopy(data)

    assert get_central_index_key_for_url(data) == expected
    assert data == original


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        (
            {
                "start": "2026-01-01",
                "end": (date(2026, 1, 1) + timedelta(days=days - 1)).isoformat(),
            },
            expected,
        )
        for days, expected in [(79, False), (80, True), (100, True), (101, False)]
    ]
    + [
        (None, False),
        ({"start": "2026-01-01"}, False),
        ({"start": "2026-02-30", "end": "2026-03-31"}, False),
        ({"start": None, "end": "2026-03-31"}, False),
        ({"start": "2026-03-31", "end": "2026-01-01"}, False),
        (_record(start="20260101", end="20260331", val=None, filed=None), False),
    ],
)
def test_is_quarter_record_checks_only_dates_and_inclusive_days(record, expected):
    """Both endpoints count toward 80–100 days; only the period is checked, not the amount or filing date."""
    assert is_quarter_record(record) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2024-02-29", True),
        ("2026-02-29", False),
        ("2026-04-31", False),
        ("0000-01-01", False),
        ("2026-00-01", False),
        ("2026-13-01", False),
        ("2026-01-00", False),
        ("2026-01-32", False),
        ("２０２６-01-01", False),
        ("9999-12-31", True),
    ],
)
def test_record_dates_respect_calendar(value, expected):
    """Invalid leap years, month lengths, years and character formats are left out of the calculation."""
    record = _record(start=value, end=value, filed=value)

    assert is_valid_financial_record(record) is expected


def test_add_source_fields_copies_record_and_rejects_bad_accessions():
    """Adds the exact SEC link; the shallow copy keeps extra fields and the input is not modified."""
    record = _record(details={"note": "test extra field"})
    original = deepcopy(record)

    result = add_source_fields(record, "789019", NET_INCOME_TAG)

    assert result is not record
    assert result == {
        **record,
        "tag": NET_INCOME_TAG,
        "filing_url": (
            "https://www.sec.gov/Archives/edgar/data/789019/"
            "000119312526191507/0001193125-26-191507-index.html"
        ),
    }
    assert result["details"] is record["details"]  # The shallow copy shares nested objects.
    assert record == original

    for accession in (None, 123, "", "   "):
        invalid = _record(accn=accession)
        before = deepcopy(invalid)
        assert add_source_fields(invalid, "789019", REVENUE_TAG) is None
        assert invalid == before
    assert add_source_fields({}, "789019", REVENUE_TAG) is None
    assert add_source_fields(None, "789019", REVENUE_TAG) is None


def test_deduplicate_records_keeps_latest_and_rejects_conflicting_ties():
    """Different values filed on the latest same day are not picked arbitrarily; other periods stay and the input is unchanged."""
    older = _record(val=90, filed="2026-04-28")
    latest = _record(val=100, filed="2026-04-30")
    tied = _record(val=999, filed="2026-04-30")
    other_period = _record(start="2026-04-01", end="2026-06-30", val=110)
    # The older record comes later, making sure it does not overwrite the newer one seen first.
    records = [latest, older, tied, other_period]
    original = deepcopy(records)

    conflict_sources = {}
    result = deduplicate_records(records, conflict_sources)

    assert result == {
        ("2026-04-01", "2026-06-30"): other_period,
    }
    assert conflict_sources == {("2026-01-01", "2026-03-31"): [latest, tied]}
    assert records == original
    assert deduplicate_records([older, latest])["2026-01-01", "2026-03-31"] == latest
    assert deduplicate_records([]) == {}


def test_sort_records_by_end_returns_new_list_for_list_and_dictionary_values():
    """Returns a new list sorted by end date descending, and also accepts the values of the deduplication dict."""
    first = _record()
    second = _record(start="2026-04-01", end="2026-06-30")
    records = [first, second]
    original = deepcopy(records)

    result = sort_records_by_end(records)

    assert result == [second, first]
    assert result is not records
    assert records == original
    unique_records = deduplicate_records(records)
    assert sort_records_by_end(unique_records.values()) == [second, first]
    assert list(unique_records.values()) == records
    empty = []
    assert sort_records_by_end(empty) == []
    assert sort_records_by_end(empty) is not empty
