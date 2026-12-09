"""Reading, validation, sourcing, deduplication and sorting of financial records."""

from datetime import date
from json import dumps
from math import isfinite

from app.constants.api import SEC_ARCHIVES_BASE_URL


def _parse_date(value):
    """Converts a valid YYYY-MM-DD to a date; otherwise returns None."""
    if not isinstance(value, str) or len(value) != 10:
        return None
    if value[4] != "-" or value[7] != "-":
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def is_valid_financial_record(record):
    """Checks the amount, accession number and dates; zero and negative values are valid."""
    if not isinstance(record, dict):
        return False

    value = record.get("val")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not isfinite(value):
        return False

    accession_number = record.get("accn")
    if not isinstance(accession_number, str) or not accession_number.strip():
        return False

    start = _parse_date(record.get("start"))
    end = _parse_date(record.get("end"))
    filed = _parse_date(record.get("filed"))
    return start is not None and end is not None and filed is not None and start <= end


def get_us_dollar_records(data, tag):
    """Reads the USD list for the given tag; returns [] when missing."""
    records = data
    for key in ("facts", "us-gaap", tag, "units", "USD"):
        if not isinstance(records, dict):
            return []
        records = records.get(key)
    return records if isinstance(records, list) else []


def get_central_index_key_for_url(data):
    """Reads and normalizes the CIK needed for source links."""
    if not isinstance(data, dict):
        return None

    raw_central_index_key = data.get("cik")
    if isinstance(raw_central_index_key, bool) or not isinstance(
        raw_central_index_key, (int, str)
    ):
        return None

    central_index_key_text = str(raw_central_index_key).strip()
    if not central_index_key_text.isascii() or not central_index_key_text.isdigit():
        return None
    if len(central_index_key_text) > 10 or int(central_index_key_text) == 0:
        return None

    return str(int(central_index_key_text))


def is_quarter_record(record):
    """Selects quarter candidates covering 80–100 days, using normalized start and end dates."""
    if not isinstance(record, dict):
        return False

    start = _parse_date(record.get("start"))
    end = _parse_date(record.get("end"))
    return start is not None and end is not None and 80 <= (end - start).days + 1 <= 100


def add_source_fields(record, central_index_key, tag):
    """Copies the record and adds the metric tag and the SEC filing index link."""
    if not isinstance(record, dict):
        return None

    accession_number = record.get("accn")
    if not isinstance(accession_number, str) or not accession_number.strip():
        return None

    result = record.copy()
    result["tag"] = tag
    clean_accession_number = accession_number.replace("-", "")
    result["filing_url"] = (
        f"{SEC_ARCHIVES_BASE_URL}/"
        f"{central_index_key}/{clean_accession_number}/{accession_number}-index.html"
    )
    return result


def deduplicate_records(records, conflict_sources=None):
    """Deduplicates valid records of the same metric and unit by period; different values filed on the latest same day are kept as conflicts.

    The caller filters by metric and USD first. A dict may be passed in to receive the periods and all latest conflicting sources;
    the return value still contains only usable records, and the input records are not modified.
    """
    if conflict_sources is None:
        conflict_sources = {}
    latest_records_by_period = {}
    for record in records:
        period = (record["start"], record["end"])
        latest_records = latest_records_by_period.get(period)
        if latest_records is None or record["filed"] > latest_records[0]["filed"]:
            latest_records_by_period[period] = [record]
        elif record["filed"] == latest_records[0]["filed"]:
            latest_records.append(record)

    unique_records = {}
    for period, latest_records in latest_records_by_period.items():
        ordered_records = sorted(
            latest_records,
            key=lambda record: (
                record["accn"],
                dumps(record, sort_keys=True, default=str),
            ),
        )
        values = set()
        for record in ordered_records:
            values.add(record["val"])
        if len(values) > 1:
            conflict_sources[period] = ordered_records
        else:
            unique_records[period] = ordered_records[0]

    return unique_records


def sort_records_by_end(records):
    """Puts the records in a new list sorted by end from newest to oldest; the caller's list keeps its order."""
    return sorted(records, key=lambda record: record["end"], reverse=True)
