"""Store a filing's paragraphs and section labels so a filing is parsed once.

The HTML cache keeps the document the SEC published, which never changes. The
rows here are derived from that document by code, so each row carries the
version of the rules that produced it.
"""

from sqlalchemy import insert, select

from app.database import engine
from app.services.filing.filing_paragraph_service import (
    extract_filing_paragraphs_with_headings,
)
from app.services.filing.filing_section_service import assign_section_labels
from app.services.sec.sec_filing_html_service import get_cached_filing_html
from app.tables import sec_filing_paragraphs

# Raise by one whenever the paragraph extraction or the section rules change.
# Rows saved under an older version are then ignored and new rows are written.
# Version 2: a 10-Q label starts with Part I when the filing has no Part I heading.
PARAGRAPH_EXTRACTION_VERSION = 2


def get_cached_filing_paragraphs(
    central_index_key, filing_accession_number: str, filing_url: str, form: str
) -> list[dict]:
    """Return every paragraph of a filing, in document order.

    Each paragraph is a dictionary with "paragraph_number" (one-based position
    in the filing), "paragraph_text", "is_heading" and "section_label" (None
    before the first section, and for every paragraph of a form other than
    10-K and 10-Q). central_index_key and filing_url are only used to download
    the filing when its HTML is not cached yet.
    """
    paragraph_select_statement = (
        select(
            sec_filing_paragraphs.c.paragraph_number,
            sec_filing_paragraphs.c.paragraph_text,
            sec_filing_paragraphs.c.is_heading,
            sec_filing_paragraphs.c.section_label,
        )
        .where(
            sec_filing_paragraphs.c.filing_accession_number == filing_accession_number,
            sec_filing_paragraphs.c.extraction_version == PARAGRAPH_EXTRACTION_VERSION,
        )
        # A database returns rows in no guaranteed order unless one is asked for.
        .order_by(sec_filing_paragraphs.c.paragraph_number)
    )
    with engine.connect() as connection:
        saved_rows = connection.execute(paragraph_select_statement).mappings().all()

    # Case 1: This filing is already saved under the current version. Reuse it.
    if saved_rows:
        return [dict(saved_row) for saved_row in saved_rows]

    # Case 2: Parse the filing once and save every paragraph.
    filing_html = get_cached_filing_html(
        central_index_key, filing_accession_number, filing_url
    )
    extracted_paragraphs = extract_filing_paragraphs_with_headings(filing_html)
    # Only 10-K and 10-Q are organized by the Item headings the rules look for.
    if form in {"10-K", "10-Q"}:
        section_labels = assign_section_labels(extracted_paragraphs, form)
    else:
        section_labels = [None] * len(extracted_paragraphs)

    paragraphs = [
        {
            "paragraph_number": paragraph_number,
            "paragraph_text": paragraph_text,
            "is_heading": is_heading,
            "section_label": section_label,
        }
        for paragraph_number, (
            (paragraph_text, is_heading),
            section_label,
        ) in enumerate(zip(extracted_paragraphs, section_labels), start=1)
    ]
    if not paragraphs:
        return paragraphs

    # engine.begin() opens one transaction: either every row is saved or, when
    # an insert fails, none is, so a filing is never left half saved.
    with engine.begin() as connection:
        connection.execute(
            insert(sec_filing_paragraphs),
            [
                {
                    "filing_accession_number": filing_accession_number,
                    "extraction_version": PARAGRAPH_EXTRACTION_VERSION,
                    **paragraph,
                }
                for paragraph in paragraphs
            ],
        )
    return paragraphs
