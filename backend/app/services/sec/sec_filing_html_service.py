from datetime import datetime, timezone

from sqlalchemy import insert, select

from app.clients.sec_client import get_filing_html
from app.database import engine
from app.tables import sec_filing_html_cache


def get_cached_filing_html(central_index_key, filing_accession_number, filing_url):
    """Stores one primary document per filing, without time-based expiry."""
    cache_select_statement = select(sec_filing_html_cache.c.filing_html).where(
        sec_filing_html_cache.c.filing_accession_number == filing_accession_number
    )
    with engine.connect() as connection:
        saved_html = connection.execute(cache_select_statement).scalar_one_or_none()

    # Case 1: This filing's primary document is already saved. Reuse it.
    if saved_html is not None:
        return saved_html

    # Case 2: Download before inserting so a failed request leaves no cache row.
    filing_html = get_filing_html(filing_url)
    cache_insert_statement = insert(sec_filing_html_cache).values(
        filing_accession_number=filing_accession_number,
        central_index_key=central_index_key,
        filing_url=filing_url,
        filing_html=filing_html,
        fetched_at=datetime.now(timezone.utc),
    )
    with engine.begin() as connection:
        connection.execute(cache_insert_statement)
    return filing_html
