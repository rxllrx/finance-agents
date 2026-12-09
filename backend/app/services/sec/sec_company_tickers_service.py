from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, select, update

from app.clients.sec_client import get_company_tickers
from app.database import engine
from app.tables import sec_company_tickers_cache


def get_cached_company_tickers():
    """Caches the complete company mapping in one shared row for 24 hours."""
    cache_key = "company_tickers"
    cache_select_statement = select(sec_company_tickers_cache).where(
        sec_company_tickers_cache.c.cache_key == cache_key
    )
    with engine.connect() as connection:
        saved_tickers = (
            connection.execute(cache_select_statement).mappings().one_or_none()
        )

    # Case 1: A fresh shared mapping serves every ticker without a download.
    if saved_tickers is not None:
        cache_age = datetime.now(timezone.utc) - saved_tickers["fetched_at"]
        if cache_age < timedelta(hours=24):
            return saved_tickers["company_tickers_data"]

    # Download first: failures must not replace data or extend its lifetime.
    company_tickers = get_company_tickers()
    cache_values = {
        "company_tickers_data": company_tickers,
        "fetched_at": datetime.now(timezone.utc),
    }
    if saved_tickers is None:
        # Case 2: No mapping exists. Save the first complete response.
        cache_write_statement = insert(sec_company_tickers_cache).values(
            cache_key=cache_key, **cache_values
        )
    else:
        # Case 3: The mapping is at least 24 hours old. Update the same row.
        cache_write_statement = (
            update(sec_company_tickers_cache)
            .where(sec_company_tickers_cache.c.cache_key == cache_key)
            .values(**cache_values)
        )
    with engine.begin() as connection:
        connection.execute(cache_write_statement)
    return company_tickers


def get_central_index_key(ticker):
    """Finds a numeric CIK in the cached mapping; returns None if absent."""
    normalized_ticker = ticker.strip().upper()
    company_tickers = get_cached_company_tickers()
    for company in company_tickers.values():
        if company["ticker"] == normalized_ticker:
            return company["cik_str"]
    return None
