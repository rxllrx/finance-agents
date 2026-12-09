from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, select, update

from app.clients.sec_client import get_company_information, get_company_submission_file
from app.database import engine
from app.tables import sec_company_submissions_cache


def get_cached_company_submissions(central_index_key, include_history=False):
    """Caches submissions for one hour, optionally including the older filing files."""
    cache_select_statement = select(sec_company_submissions_cache).where(
        sec_company_submissions_cache.c.central_index_key == central_index_key
    )
    with engine.connect() as connection:
        saved_submissions = (
            connection.execute(cache_select_statement).mappings().one_or_none()
        )

    current_time = datetime.now(timezone.utc)
    if saved_submissions is not None and current_time - saved_submissions[
        "fetched_at"
    ] < timedelta(hours=1):
        company_submissions = saved_submissions["company_submissions_data"]
        fetched_at = saved_submissions["fetched_at"]
        if not include_history or "historical" in company_submissions["filings"]:
            return company_submissions
    else:
        company_submissions = get_company_information(central_index_key)
        fetched_at = current_time

    # Enrich a fresh row without extending its original refresh deadline.
    # Download all requested files before writing, preserving the cache on failure.
    if include_history:
        company_submissions["filings"]["historical"] = [
            get_company_submission_file(filing_file["name"])
            for filing_file in company_submissions["filings"]["files"]
        ]

    cache_values = {
        "company_submissions_data": company_submissions,
        "fetched_at": fetched_at,
    }
    if saved_submissions is None:
        # Case 2: Save the first response for this company.
        cache_write_statement = insert(sec_company_submissions_cache).values(
            central_index_key=central_index_key, **cache_values
        )
    else:
        # Refresh or enrich the existing company row.
        cache_write_statement = (
            update(sec_company_submissions_cache)
            .where(
                sec_company_submissions_cache.c.central_index_key == central_index_key
            )
            .values(**cache_values)
        )
    with engine.begin() as connection:
        connection.execute(cache_write_statement)
    return company_submissions
