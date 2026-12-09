"""Offline cache regression with real SQL operations on an isolated SQLite table.

JSONB and PostgreSQL driver behavior require separate PostgreSQL acceptance.
The UTC adapter restores timezone information that SQLite does not preserve.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import httpx
import pytest
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Integer,
    MetaData,
    Table,
    create_engine,
    event,
    insert,
    select,
)
from sqlalchemy.types import TypeDecorator

from app.services.sec import sec_company_facts_service


class UtcTimestamp(TypeDecorator):
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


@pytest.fixture
def cache_database(monkeypatch):
    database_engine = create_engine("sqlite://")
    metadata = MetaData()
    cache_table = Table(
        "sec_company_facts_cache",
        metadata,
        Column("central_index_key", Integer, primary_key=True, autoincrement=False),
        Column("company_facts_data", JSON, nullable=False),
        Column("fetched_at", UtcTimestamp(), nullable=False),
    )
    metadata.create_all(database_engine)
    monkeypatch.setattr(sec_company_facts_service, "engine", database_engine)
    monkeypatch.setattr(
        sec_company_facts_service, "sec_company_facts_cache", cache_table
    )
    yield database_engine, cache_table
    database_engine.dispose()


@pytest.fixture
def cache_clock(monkeypatch):
    controlled_datetime = Mock(wraps=datetime)
    controlled_datetime.now.return_value = datetime(
        2026, 10, 31, 12, tzinfo=timezone.utc
    )
    monkeypatch.setattr(sec_company_facts_service, "datetime", controlled_datetime)
    return controlled_datetime


@pytest.fixture
def company_facts_download(monkeypatch):
    download = Mock(side_effect=AssertionError("Unexpected Company Facts download"))
    monkeypatch.setattr(sec_company_facts_service, "get_company_facts", download)
    return download


def read_cache_rows(database_engine, cache_table):
    with database_engine.connect() as connection:
        return [
            dict(cache_record)
            for cache_record in connection.execute(
                select(cache_table).order_by(cache_table.c.central_index_key)
            ).mappings()
        ]


def save_cache_record(
    database_engine, cache_table, central_index_key, payload, fetched_at
):
    with database_engine.begin() as connection:
        connection.execute(
            insert(cache_table).values(
                central_index_key=central_index_key,
                company_facts_data=payload,
                fetched_at=fetched_at,
            )
        )


def test_missing_cache_saves_complete_payload_and_successful_download_time(
    cache_database, cache_clock, company_facts_download
):
    database_engine, cache_table = cache_database
    downloaded_payload = {"cik": 789019, "facts": {"example": {"values": [0, -20, 30]}}}
    successful_fetch_time = cache_clock.now.return_value + timedelta(seconds=3)

    def download_company_facts(central_index_key):
        cache_clock.now.return_value = successful_fetch_time
        return downloaded_payload

    company_facts_download.side_effect = download_company_facts

    returned_payload = sec_company_facts_service.get_cached_company_facts(789019)

    assert returned_payload == downloaded_payload
    company_facts_download.assert_called_once_with(789019)
    assert read_cache_rows(database_engine, cache_table) == [
        {
            "central_index_key": 789019,
            "company_facts_data": downloaded_payload,
            "fetched_at": successful_fetch_time,
        }
    ]


def test_fresh_cache_returns_saved_payload_without_download_or_timestamp_change(
    cache_database, cache_clock, company_facts_download
):
    database_engine, cache_table = cache_database
    saved_payload = {"cik": 789019, "facts": {"example": {"values": [100]}}}
    fetched_at = cache_clock.now.return_value - timedelta(
        hours=23, minutes=59, seconds=59
    )
    save_cache_record(database_engine, cache_table, 789019, saved_payload, fetched_at)
    original_records = read_cache_rows(database_engine, cache_table)

    returned_payload = sec_company_facts_service.get_cached_company_facts(789019)

    assert returned_payload == saved_payload
    company_facts_download.assert_not_called()
    assert read_cache_rows(database_engine, cache_table) == original_records


@pytest.mark.parametrize("cache_age", [timedelta(hours=24), timedelta(hours=25)])
def test_expired_cache_replaces_only_the_requested_company_record(
    cache_database, cache_clock, company_facts_download, cache_age
):
    database_engine, cache_table = cache_database
    previous_fetch_time = cache_clock.now.return_value - cache_age
    save_cache_record(
        database_engine,
        cache_table,
        789019,
        {"cik": 789019, "facts": {"old": True}},
        previous_fetch_time,
    )
    other_payload = {"cik": 320193, "facts": {"other_company": True}}
    save_cache_record(
        database_engine, cache_table, 320193, other_payload, previous_fetch_time
    )
    downloaded_payload = {"cik": 789019, "facts": {"updated": {"values": [5, 10]}}}
    successful_fetch_time = cache_clock.now.return_value + timedelta(seconds=3)

    def download_company_facts(central_index_key):
        cache_clock.now.return_value = successful_fetch_time
        return downloaded_payload

    company_facts_download.side_effect = download_company_facts

    returned_payload = sec_company_facts_service.get_cached_company_facts(789019)

    assert returned_payload == downloaded_payload
    company_facts_download.assert_called_once_with(789019)
    assert read_cache_rows(database_engine, cache_table) == [
        {
            "central_index_key": 320193,
            "company_facts_data": other_payload,
            "fetched_at": previous_fetch_time,
        },
        {
            "central_index_key": 789019,
            "company_facts_data": downloaded_payload,
            "fetched_at": successful_fetch_time,
        },
    ]


@pytest.mark.parametrize("existing_cache", [False, True], ids=["missing", "expired"])
def test_download_failure_does_not_create_or_refresh_cache(
    cache_database, cache_clock, company_facts_download, existing_cache
):
    database_engine, cache_table = cache_database
    if existing_cache:
        save_cache_record(
            database_engine,
            cache_table,
            789019,
            {"cik": 789019, "facts": {"old": True}},
            cache_clock.now.return_value - timedelta(hours=25),
        )
    original_records = read_cache_rows(database_engine, cache_table)
    company_facts_download.side_effect = httpx.TimeoutException(
        "Controlled SEC timeout"
    )

    with pytest.raises(httpx.TimeoutException, match="Controlled SEC timeout"):
        sec_company_facts_service.get_cached_company_facts(789019)

    company_facts_download.assert_called_once_with(789019)
    assert read_cache_rows(database_engine, cache_table) == original_records


def test_failed_update_rolls_back_payload_and_timestamp(
    cache_database, cache_clock, company_facts_download
):
    database_engine, cache_table = cache_database
    save_cache_record(
        database_engine,
        cache_table,
        789019,
        {"cik": 789019, "facts": {"old": True}},
        cache_clock.now.return_value - timedelta(hours=25),
    )
    original_records = read_cache_rows(database_engine, cache_table)
    company_facts_download.side_effect = None
    company_facts_download.return_value = {"cik": 789019, "facts": {"new": True}}

    def reject_cache_update(
        connection, cursor, statement, parameters, context, executemany
    ):
        if statement.lstrip().upper().startswith("UPDATE "):
            raise RuntimeError("Controlled database write failure")

    event.listen(database_engine, "after_cursor_execute", reject_cache_update)
    try:
        with pytest.raises(RuntimeError, match="Controlled database write failure"):
            sec_company_facts_service.get_cached_company_facts(789019)
    finally:
        event.remove(database_engine, "after_cursor_execute", reject_cache_update)

    company_facts_download.assert_called_once_with(789019)
    assert read_cache_rows(database_engine, cache_table) == original_records
