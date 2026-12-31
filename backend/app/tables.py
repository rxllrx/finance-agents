from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.database import engine

metadata = MetaData()

sec_company_facts_cache = Table(
    "sec_company_facts_cache",
    metadata,
    Column("central_index_key", BigInteger, primary_key=True, autoincrement=False),
    Column("company_facts_data", JSONB, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
)

sec_company_tickers_cache = Table(
    "sec_company_tickers_cache",
    metadata,
    Column("cache_key", String(100), primary_key=True),
    Column("company_tickers_data", JSONB, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
)

sec_company_submissions_cache = Table(
    "sec_company_submissions_cache",
    metadata,
    Column("central_index_key", BigInteger, primary_key=True, autoincrement=False),
    Column("company_submissions_data", JSONB, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
)

sec_filing_html_cache = Table(
    "sec_filing_html_cache",
    metadata,
    Column("filing_accession_number", String(100), primary_key=True),
    Column("central_index_key", BigInteger, nullable=False),
    Column("filing_url", Text, nullable=False),
    Column("filing_html", Text, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
)

# One row per paragraph of a filing, derived from sec_filing_html_cache.
# The three primary key columns together identify a row: the same filing has
# one set of rows per extraction version.
sec_filing_paragraphs = Table(
    "sec_filing_paragraphs",
    metadata,
    Column("filing_accession_number", String(100), primary_key=True),
    # Raised in code whenever the extraction or section rules change.
    Column("extraction_version", Integer, primary_key=True, autoincrement=False),
    # One-based position in the filing, the same number text evidence uses.
    Column("paragraph_number", Integer, primary_key=True, autoincrement=False),
    Column("paragraph_text", Text, nullable=False),
    Column("is_heading", Boolean, nullable=False),
    # For example "Item 1A" or "Part I, Item 2"; null before the first section.
    Column("section_label", String(100), nullable=True),
)

# Runs of the filing agent in app/agents/filing_agent.
single_agent_runs = Table(
    "single_agent_runs",
    metadata,
    Column("run_identifier", BigInteger, primary_key=True, autoincrement=True),
    # Null for a run started from a script, which no user owns.
    Column("owner_username", Text, nullable=True),
    # The thread the run belongs to: the runs of one conversation share it.
    # Null for runs saved before this column existed.
    Column("thread_identifier", Text, nullable=True),
    # Null when the run failed before it produced an answer.
    Column("result_snapshot", JSONB(none_as_null=True), nullable=True),
    Column("question", Text, nullable=False),
    Column("status", String(20), nullable=False),
    Column("limit_reached", String(20), nullable=True),
    Column("model_call_count", Integer, nullable=False),
    Column("input_token_count", Integer, nullable=False),
    Column("output_token_count", Integer, nullable=False),
    # The cache counts are already part of input_token_count.
    Column("cache_read_token_count", Integer, nullable=True),
    Column("cache_write_token_count", Integer, nullable=True),
    # Null when the model has no entry in the price table.
    Column("estimated_cost_usd", Numeric(10, 6), nullable=True),
    Column("duration_milliseconds", Integer, nullable=False),
    Column("steps", JSONB, nullable=False),
    # Null when the run failed, because it then has no checked final answer.
    Column("checked_claim_count", Integer, nullable=True),
    Column("failed_claim_count", Integer, nullable=True),
    Column("revised_claim_count", Integer, nullable=True),
    Column("revision_count", Integer, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

if __name__ == "__main__":
    metadata.create_all(engine)
