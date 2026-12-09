from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, select, update

from app.clients.sec_client import get_company_facts
from app.database import engine
from app.tables import sec_company_facts_cache


def get_cached_company_facts(cik):
    """Returns SEC Company Facts for a CIK, cached in the database for 24 hours.

    Downloads and inserts on the first request, reuses fresh data, and refreshes stale data in place.
    """
    company_facts_statement = select(sec_company_facts_cache).where(
        sec_company_facts_cache.c.central_index_key == cik
    )
    with engine.begin() as connection:
        saved_facts = (
            connection.execute(company_facts_statement).mappings().one_or_none()
        )

    # Case 1: No cache exists. Download the data, save it, then return it.
    if saved_facts is None:
        company_facts = get_company_facts(cik)
        fact_insert_statement = insert(sec_company_facts_cache).values(
            central_index_key=cik,
            company_facts_data=company_facts,
            fetched_at=datetime.now(timezone.utc),
        )

        with engine.begin() as connection:
            connection.execute(fact_insert_statement)

        return company_facts

    fetched_at_time = saved_facts["fetched_at"]
    current_utc_time = datetime.now(timezone.utc)

    cache_age = current_utc_time - fetched_at_time

    # Case 2: The cache is less than 24 hours old. Reuse the saved data.
    if cache_age < timedelta(hours=24):
        return saved_facts["company_facts_data"]

    # Case 3: The cache is at least 24 hours old. Refresh the existing row.
    # Download first so a request failure preserves the old data and timestamp.
    refreshed_company_facts = get_company_facts(cik)
    company_facts_update_statement = (
        update(sec_company_facts_cache)
        .where(sec_company_facts_cache.c.central_index_key == cik)
        .values(
            company_facts_data=refreshed_company_facts,
            fetched_at=datetime.now(timezone.utc),
        )
    )

    with engine.begin() as connection:
        connection.execute(company_facts_update_statement)

    return refreshed_company_facts
