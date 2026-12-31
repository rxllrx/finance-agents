"""The six read-only SEC tools the filing agent can call.

Each tool is a plain function: it takes plain arguments and returns a plain
dictionary. A problem the model can react to, such as an unknown ticker or a
search with no match, is returned under the "error" key instead of being
raised, so the model can read it and try again with different arguments.

The usual order of calls is search_companies (find the ticker), list_filings
(find a filing and its accession number), then get_financial_facts for a
reported number or search_filing_text for wording from the filing. To read
one section of a 10-K or 10-Q from start to finish, list_filing_sections
(find the section's label) comes before read_filing_section.
"""

import os
from typing import Any

import httpx
from langsmith import traceable
from pydantic import ValidationError
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.constants.api import SEC_ARCHIVES_BASE_URL
from app.schemas.agents.filing_agents.models import (
    FilingEvidenceCompany,
    FilingEvidenceSource,
    FilingReportedNumericRecord,
    FilingTextRecord,
    GetFinancialFactsArguments,
    ListFilingsArguments,
    ListFilingSectionsArguments,
    ReadFilingSectionArguments,
    SearchCompaniesArguments,
    SearchFilingTextArguments,
)
from app.services.filing.filing_paragraph_cache_service import (
    get_cached_filing_paragraphs,
)
from app.services.financial.util import deduplicate_records, sort_records_by_end
from app.services.sec.sec_company_facts_service import get_cached_company_facts
from app.services.sec.sec_company_submissions_service import (
    get_cached_company_submissions,
)
from app.services.sec.sec_company_tickers_service import (
    get_cached_company_tickers,
    get_central_index_key,
)

# search_filing_text returns at most this many passages, best match first.
MAXIMUM_PASSAGES = 5
# The environment variable that chooses how search_filing_text scores paragraphs:
# "keyword" (TF-IDF, used when the variable is not set) or "embedding".
SEARCH_METHOD_VARIABLE = "FILING_TEXT_SEARCH_METHOD"
# read_filing_section returns at most this many paragraphs per call. Starting
# value: a run has few model calls, and 80 lets a long section such as a
# 145-paragraph Risk Factors section be read in two calls.
SECTION_PAGE_SIZE = 80
# Only these forms are organized by the Item headings the section tools rely on.
SECTION_FORMS = {"10-K", "10-Q"}


# @traceable(run_type="tool") records each call as a "tool" run in LangSmith
# when tracing is switched on. With tracing off it calls the function as is.
@traceable(run_type="tool")
def search_companies(query: str) -> dict:
    """Find companies by ticker or by part of the company name.

    Returns "query" and "companies": up to five matches, each with "ticker"
    and "title" (the company name as the SEC lists it). An empty query or a
    query with no match adds an "error" message.
    """
    query = query.strip()
    # Compare in lower case so "Apple", "APPLE" and "apple" all match.
    normalized_query = query.lower()
    result: dict = {"query": query, "companies": []}
    if not normalized_query:
        return {
            **result,
            "error": "Query is empty. Provide a ticker or a company name.",
        }

    exact_ticker_matches = []
    title_matches = []
    # The cached SEC mapping has one entry per company: its CIK, ticker and name.
    for company in get_cached_company_tickers().values():
        match = {"ticker": company["ticker"], "title": company["title"]}
        if company["ticker"].lower() == normalized_query:
            exact_ticker_matches.append(match)
        elif normalized_query in company["title"].lower():
            title_matches.append(match)

    # An exact ticker match goes first so the five-match limit cannot cut it off.
    result["companies"] = (exact_ticker_matches + title_matches)[:5]
    if not result["companies"]:
        return {
            **result,
            "error": "No company found. Try a different name or a ticker.",
        }
    return result


@traceable(run_type="tool")
def list_filings(ticker: str, form: str | None = None) -> dict:
    """List a company's most recent filings, newest first.

    form narrows the list to one form type ("10-K", "10-Q", "8-K" or "20-F");
    None keeps all four. Returns "ticker" and "filings": up to ten filings,
    each with "form", "filing_date" (the day it was submitted), "report_date"
    (the last day of the period it covers), "accession_number" (the SEC's
    identifier for the filing), "primary_document" and "filing_url".
    An unknown ticker adds an "error" message.
    """
    ticker = ticker.strip().upper()
    result: dict = {"ticker": ticker, "filings": []}
    # The SEC identifies a company by its Central Index Key (CIK), not its ticker.
    central_index_key = get_central_index_key(ticker)
    if central_index_key is None:
        return {**result, "error": "Ticker not found."}
    company_submissions = get_cached_company_submissions(central_index_key)
    # "recent" holds the filings as parallel lists, newest first: position n of
    # every list describes the same filing.
    recent = company_submissions["filings"]["recent"]
    # The submissions data pads the CIK with zeros; archive links omit them.
    central_index_key = company_submissions["cik"].lstrip("0")

    reports = []
    if form is None:
        wanted_forms = ["10-K", "10-Q", "8-K", "20-F"]
    else:
        wanted_forms = [form]
    # zip walks the parallel lists together, one filing per step.
    for filing_form, filing_date, accession_number, document, report_date in zip(
        recent["form"],
        recent["filingDate"],
        recent["accessionNumber"],
        recent["primaryDocument"],
        recent["reportDate"],
    ):
        if filing_form in wanted_forms:
            # The archive link uses the accession number without its dashes.
            clean_accession_number = accession_number.replace("-", "")
            reports.append(
                {
                    "form": filing_form,
                    "filing_date": filing_date,
                    "accession_number": accession_number,
                    "primary_document": document,
                    "report_date": report_date,
                    "filing_url": (
                        f"{SEC_ARCHIVES_BASE_URL}/"
                        f"{central_index_key}/{clean_accession_number}/{document}"
                    ),
                }
            )

            # Ten filings give the model enough to choose from.
            if len(reports) == 10:
                break

    result["filings"] = reports
    return result


def build_reported_numeric_record(
    record: dict, company: FilingEvidenceCompany, concept: str
) -> FilingReportedNumericRecord:
    """Turn one SEC Company Facts record into a reported record with its source.

    record is one item of get_financial_facts's "records": the SEC fields
    ("val", "accn", "form", "filed", "start", "end") plus "unit". The source
    link points to the filing's index page, because Company Facts does not
    give the name of the filing's main document.
    """
    accession_number = record["accn"]
    clean_accession_number = accession_number.replace("-", "")
    filing_url = (
        f"{SEC_ARCHIVES_BASE_URL}/{company.central_index_key}/"
        f"{clean_accession_number}/{accession_number}-index.html"
    )
    filing_evidence_source = FilingEvidenceSource(
        accession_number=accession_number,
        form=record["form"],
        filing_date=record["filed"],
        filing_url=filing_url,
    )

    return FilingReportedNumericRecord(
        company=company,
        concept=concept,
        value=record["val"],
        unit=record["unit"],
        start_date=record["start"],
        end_date=record["end"],
        source=filing_evidence_source,
    )


@traceable(run_type="tool")
def get_financial_facts(ticker: str, concept: str) -> dict:
    """Read the most recent reported values of one US-GAAP concept.

    concept is the exact XBRL concept name without its namespace, for example
    "Revenues" or "NetIncomeLoss". Returns "ticker", "concept" and "records":
    up to five records, newest period first. Each record keeps the SEC fields
    ("start", "end", "val", "accn", "form", "filed" and others) plus "unit".
    This first version takes no period or filing arguments, so a quarter and a
    year-to-date total that end on the same day can both appear.
    An unknown ticker or concept adds an "error" message.
    """
    ticker = ticker.strip().upper()
    concept = concept.strip()
    result: dict = {
        "ticker": ticker,
        "concept": concept,
        "records": [],
        "reported_records": [],
    }
    central_index_key = get_central_index_key(ticker)
    if central_index_key is None:
        return {**result, "error": "Ticker not found."}

    # Company Facts nests the data as facts -> taxonomy -> concept -> units.
    company_facts = get_cached_company_facts(central_index_key)
    concept_facts = company_facts.get("facts", {}).get("us-gaap", {}).get(concept)
    if concept_facts is None:
        return {**result, "error": "US-GAAP concept not found."}

    records = []
    # A concept keeps one list of records per unit, such as USD or shares.
    for unit, unit_records in concept_facts["units"].items():
        # The same period is reported again in later filings as a comparison.
        # Keep one record per period: the one filed last. A balance at a point
        # in time has no "start", so every record gets the key (None for those)
        # because the deduplication reads it.
        periods = deduplicate_records(
            {**record, "start": record.get("start")} for record in unit_records
        )
        for record in periods.values():
            records.append({**record, "unit": unit})
    # Newest period first.
    records = sort_records_by_end(records)

    # Five records keep the result short for the model.
    result["records"] = records[:5]
    # get_central_index_key returns the CIK as a number; the record stores text.
    filing_company = FilingEvidenceCompany(
        ticker=ticker, central_index_key=str(central_index_key)
    )
    for record in result["records"]:
        numeric_record = build_reported_numeric_record(
            record, filing_company, concept
        ).model_dump()
        result["reported_records"].append(numeric_record)
    return result


def find_filing(
    ticker: str, accession_number: str
) -> tuple[FilingEvidenceCompany | None, FilingEvidenceSource | None, str | None]:
    """Find one filing in a company's recent list.

    Returns three values: the company, the filing's source (form, filing date
    and URL) and an error message. When the filing is found the error message
    is None. When the ticker is unknown or the filing is not in the company's
    recent list, the company and the source are None and the error message
    says which of the two it was.
    """
    central_index_key = get_central_index_key(ticker)
    if central_index_key is None:
        return None, None, "Ticker not found."
    company_submissions = get_cached_company_submissions(central_index_key)
    recent = company_submissions["filings"]["recent"]
    central_index_key = company_submissions["cik"].lstrip("0")

    for filing_accession_number, document, form, filing_date in zip(
        recent["accessionNumber"],
        recent["primaryDocument"],
        recent["form"],
        recent["filingDate"],
    ):
        if filing_accession_number == accession_number:
            clean_accession_number = accession_number.replace("-", "")
            filing_url = (
                f"{SEC_ARCHIVES_BASE_URL}/"
                f"{central_index_key}/{clean_accession_number}/{document}"
            )
            filing_company = FilingEvidenceCompany(
                ticker=ticker, central_index_key=central_index_key
            )
            filing_source = FilingEvidenceSource(
                accession_number=accession_number,
                form=form,
                filing_date=filing_date,
                filing_url=filing_url,
            )
            return filing_company, filing_source, None
    return (
        None,
        None,
        "Filing not found. Use list_filings to get a valid accession number.",
    )


def score_paragraphs_by_keyword(paragraph_texts: list[str], query: str):
    """Return one TF-IDF similarity score per paragraph, in the order given."""
    # TF-IDF turns each paragraph into a list of word weights: a word weighs
    # more when it is frequent in that paragraph and rare in the others.
    # stop_words="english" drops common words such as "the" and "of".
    vectorizer = TfidfVectorizer(stop_words="english")
    paragraph_vectors = vectorizer.fit_transform(paragraph_texts)
    # The query is weighted with the vocabulary learned from this filing.
    query_vector = vectorizer.transform([query])
    # Cosine similarity scores each paragraph against the query: 0 means no
    # shared words, 1 means the same mix of words.
    return cosine_similarity(query_vector, paragraph_vectors).ravel()


@traceable(run_type="tool")
def search_filing_text(ticker: str, accession_number: str, query: str) -> dict:
    """Search one filing's text and return the paragraphs closest to the query.

    accession_number identifies the filing and comes from list_filings.
    Returns "ticker", "accession_number", "query" and "passages": up to five
    paragraphs with different text, best match first, each with "paragraph_number" (its one-based
    position in the filing), "similarity_score" (0 to 1), "text" (the
    complete paragraph), "is_heading" (whether it is a heading) and
    "section_label" (the Item section it belongs to, for example "Item 1A", or
    None when it is outside every section). The same
    paragraphs are also returned as "text_records", each with its company and
    source filing, for evidence collection. An unknown ticker, a filing that
    is not in the company's recent list or a query with no match adds an
    "error" message.
    """
    search_method = os.environ.get(SEARCH_METHOD_VARIABLE, "keyword")
    return search_filing_passages(
        ticker, accession_number, query, search_method, MAXIMUM_PASSAGES
    )


def search_filing_passages(
    ticker: str,
    accession_number: str,
    query: str,
    search_method: str,
    maximum_passages: int,
) -> dict:
    """Do the work of search_filing_text with a chosen search and passage count.

    search_method is "keyword" (TF-IDF) or "embedding". The result has the same
    keys as search_filing_text, with up to maximum_passages passages.
    """
    ticker = ticker.strip().upper()
    accession_number = accession_number.strip()
    query = query.strip()
    result: dict = {
        "ticker": ticker,
        "accession_number": accession_number,
        "query": query,
        "passages": [],
        "text_records": [],
    }

    filing_company, filing_source, error_message = find_filing(ticker, accession_number)
    # find_filing returns no company and no source exactly when it returns an
    # error message. Checking the two values tells the type checker they are set below.
    if filing_company is None or filing_source is None:
        return {**result, "error": error_message}

    # Complete paragraphs and table rows, in the order they appear in the filing.
    # The filing is parsed on the first call only; later calls read the saved rows.
    paragraphs = get_cached_filing_paragraphs(
        filing_company.central_index_key,
        accession_number,
        filing_source.filing_url,
        filing_source.form,
    )
    paragraph_texts = [paragraph["paragraph_text"] for paragraph in paragraphs]

    if search_method == "keyword":
        similarity_scores = score_paragraphs_by_keyword(paragraph_texts, query)
    elif search_method == "embedding":
        # Imported here, not at the top of the file: importing the module loads
        # the embedding model, which the keyword search does not need.
        from app.agents.filing_agent.embedding_search import (
            score_paragraphs_by_embedding,
        )

        similarity_scores = score_paragraphs_by_embedding(
            accession_number, paragraph_texts, query
        )
    else:
        raise ValueError(
            f'{SEARCH_METHOD_VARIABLE} must be "keyword" or "embedding", '
            f'not "{search_method}".'
        )

    passages = []
    for paragraph, similarity_score in zip(paragraphs, similarity_scores):
        if similarity_score > 0:
            passages.append(
                {
                    "paragraph_number": paragraph["paragraph_number"],
                    # A NumPy number cannot be written as JSON; float() converts it.
                    "similarity_score": float(similarity_score),
                    "text": paragraph["paragraph_text"],
                    "is_heading": paragraph["is_heading"],
                    "section_label": paragraph["section_label"],
                }
            )
    # The sort is stable, so passages with the same score keep their filing order.
    passages.sort(key=lambda passage: passage["similarity_score"], reverse=True)
    # A filing repeats some lines, such as a table row that appears in several
    # tables. Only the first copy is returned, so repeats do not use up the list.
    returned_texts = set()
    for passage in passages:
        if passage["text"] not in returned_texts:
            returned_texts.add(passage["text"])
            result["passages"].append(passage)
        if len(result["passages"]) == maximum_passages:
            break
    if not result["passages"]:
        return {
            **result,
            "error": "No passage mentions the query words. Try different words.",
        }

    # The same passages again, each with its company and source filing.
    for passage in result["passages"]:
        text_record = FilingTextRecord(
            company=filing_company,
            source=filing_source,
            paragraph_number=passage["paragraph_number"],
            text=passage["text"],
            is_heading=passage["is_heading"],
            section_label=passage["section_label"],
        ).model_dump()
        result["text_records"].append(text_record)
    return result


@traceable(run_type="tool")
def list_filing_sections(ticker: str, accession_number: str) -> dict:
    """List the Item sections of one 10-K or 10-Q, in the order they appear.

    accession_number identifies the filing and comes from list_filings.
    Returns "ticker", "accession_number", "form" and "sections". Each section
    has "section_label" (for example "Item 1A", or "Part I, Item 2" in a
    10-Q), "heading" (the text of its Item heading, which names the section),
    "first_paragraph_number" and "last_paragraph_number" (one-based positions
    in the filing), "paragraph_count" and "character_count". An unknown
    ticker, a filing that is not in the company's recent list, a form other
    than 10-K and 10-Q or a filing with no Item heading adds an "error"
    message.
    """
    ticker = ticker.strip().upper()
    accession_number = accession_number.strip()
    result: dict = {
        "ticker": ticker,
        "accession_number": accession_number,
        "form": None,
        "sections": [],
    }

    filing_company, filing_source, error_message = find_filing(ticker, accession_number)
    # find_filing returns no company and no source exactly when it returns an
    # error message. Checking the two values tells the type checker they are set below.
    if filing_company is None or filing_source is None:
        return {**result, "error": error_message}
    result["form"] = filing_source.form
    if filing_source.form not in SECTION_FORMS:
        return {
            **result,
            "error": (
                f"Sections are only available for 10-K and 10-Q filings; this "
                f"filing is a {filing_source.form}. Use search_filing_text instead."
            ),
        }

    paragraphs = get_cached_filing_paragraphs(
        filing_company.central_index_key,
        accession_number,
        filing_source.filing_url,
        filing_source.form,
    )
    # section label -> its summary. A dictionary keeps the order in which keys
    # are added, so the sections stay in filing order.
    sections_by_label = {}
    for paragraph in paragraphs:
        section_label = paragraph["section_label"]
        # Paragraphs before the first Item heading belong to no section.
        if section_label is None:
            continue
        if section_label not in sections_by_label:
            # The first paragraph of a section is its Item heading.
            sections_by_label[section_label] = {
                "section_label": section_label,
                "heading": paragraph["paragraph_text"],
                "first_paragraph_number": paragraph["paragraph_number"],
                "last_paragraph_number": paragraph["paragraph_number"],
                "paragraph_count": 0,
                "character_count": 0,
            }
        section = sections_by_label[section_label]
        section["last_paragraph_number"] = paragraph["paragraph_number"]
        section["paragraph_count"] += 1
        section["character_count"] += len(paragraph["paragraph_text"])

    result["sections"] = list(sections_by_label.values())
    if not result["sections"]:
        return {
            **result,
            "error": "No Item heading was found in this filing. Use search_filing_text instead.",
        }
    return result


@traceable(run_type="tool")
def read_filing_section(
    ticker: str,
    accession_number: str,
    section_label: str,
    start_paragraph_number: int | None = None,
) -> dict:
    """Read one Item section of a 10-K or 10-Q in order, one page at a time.

    section_label comes from list_filing_sections. start_paragraph_number is
    None for the start of the section, or the "next_paragraph_number" of the
    previous result to continue. Returns "ticker", "accession_number",
    "section_label", "text_records" (up to SECTION_PAGE_SIZE paragraphs in
    filing order, each with its company, source filing, "paragraph_number",
    "text", "is_heading" and "section_label", for evidence collection) and
    "next_paragraph_number" (where the next call should start, or None when
    the section has been read to its end). An unknown ticker, a filing that is
    not in the company's recent list, a form other than 10-K and 10-Q, a
    section label the filing does not have or a start outside the section adds
    an "error" message.
    """
    ticker = ticker.strip().upper()
    accession_number = accession_number.strip()
    section_label = section_label.strip()
    result: dict = {
        "ticker": ticker,
        "accession_number": accession_number,
        "section_label": section_label,
        "text_records": [],
        "next_paragraph_number": None,
    }

    filing_company, filing_source, error_message = find_filing(ticker, accession_number)
    # find_filing returns no company and no source exactly when it returns an
    # error message. Checking the two values tells the type checker they are set below.
    if filing_company is None or filing_source is None:
        return {**result, "error": error_message}
    if filing_source.form not in SECTION_FORMS:
        return {
            **result,
            "error": (
                f"Sections are only available for 10-K and 10-Q filings; this "
                f"filing is a {filing_source.form}. Use search_filing_text instead."
            ),
        }

    paragraphs = get_cached_filing_paragraphs(
        filing_company.central_index_key,
        accession_number,
        filing_source.filing_url,
        filing_source.form,
    )
    # The label must match exactly, which is why it is copied from list_filing_sections.
    section_paragraphs = [
        paragraph
        for paragraph in paragraphs
        if paragraph["section_label"] == section_label
    ]
    if not section_paragraphs:
        return {
            **result,
            "error": (
                "Section not found. Use list_filing_sections to get the exact "
                "section labels of this filing."
            ),
        }

    first_paragraph_number = section_paragraphs[0]["paragraph_number"]
    last_paragraph_number = section_paragraphs[-1]["paragraph_number"]
    if start_paragraph_number is None:
        start_paragraph_number = first_paragraph_number
    if not first_paragraph_number <= start_paragraph_number <= last_paragraph_number:
        return {
            **result,
            "error": (
                f"start_paragraph_number must be between {first_paragraph_number} "
                f"and {last_paragraph_number} for this section."
            ),
        }

    remaining_paragraphs = [
        paragraph
        for paragraph in section_paragraphs
        if paragraph["paragraph_number"] >= start_paragraph_number
    ]
    for paragraph in remaining_paragraphs[:SECTION_PAGE_SIZE]:
        text_record = FilingTextRecord(
            company=filing_company,
            source=filing_source,
            paragraph_number=paragraph["paragraph_number"],
            text=paragraph["paragraph_text"],
            is_heading=paragraph["is_heading"],
            section_label=paragraph["section_label"],
        ).model_dump()
        result["text_records"].append(text_record)
    # The paragraph right after this page, when the section has more to read.
    if len(remaining_paragraphs) > SECTION_PAGE_SIZE:
        result["next_paragraph_number"] = remaining_paragraphs[SECTION_PAGE_SIZE][
            "paragraph_number"
        ]
    return result


# The single place that describes every tool: tool name -> its description, its
# arguments model and its function. The key is the name the model writes when it
# asks for a tool, so it must match the function name exactly.
# "description" tells the model what the tool does and when to use it.
# "arguments_model" validates the arguments the model wrote and is also the
# source of the parameter schema sent to the model.
# "function" is called with the validated arguments.
TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "search_companies": {
        "description": (
            "Find SEC-registered companies by ticker or part of a company name. "
            "Returns up to five matches, each with its ticker and company name. "
            "Use this first when you are not sure of a company's ticker."
        ),
        "arguments_model": SearchCompaniesArguments,
        "function": search_companies,
    },
    "list_filings": {
        "description": (
            "List a company's most recent 10-K, 10-Q, 8-K and 20-F filings, newest "
            "first. Form 20-F includes annual reports from foreign issuers such as "
            "TSM. Returns up to ten filings, each with its form, filing date, report "
            "date, accession number and URL. Use this before search_filing_text to "
            "get the accession number of the filing you want to read."
        ),
        "arguments_model": ListFilingsArguments,
        "function": list_filings,
    },
    "get_financial_facts": {
        "description": (
            "Look up one US-GAAP concept in SEC Company Facts. Returns the five most "
            "recent reported records, newest period first, each with its period "
            "dates, value, unit, form, filing date and accession number. The result "
            "can mix quarterly, year-to-date and annual periods, so read each "
            "record's start and end dates to pick the period you need."
        ),
        "arguments_model": GetFinancialFactsArguments,
        "function": get_financial_facts,
    },
    "search_filing_text": {
        "description": (
            "Search the text of one SEC filing. Returns up to five complete "
            "paragraphs or table rows ranked by word similarity to the query, each "
            "with its one-based paragraph number, similarity score and "
            "section_label (the Item section it belongs to, for example Item 1A; "
            "null outside every section and for forms other than 10-K and 10-Q). "
            "A short "
            "heading can rank above body text. For exact amounts, search for "
            "specific financial line names. Use list_filings first to get the "
            "accession number."
        ),
        "arguments_model": SearchFilingTextArguments,
        "function": search_filing_text,
    },
    "list_filing_sections": {
        "description": (
            "List the Item sections of one 10-K or 10-Q in filing order. Returns "
            "each section's section_label, the heading text that names it (for "
            "example Item 1A. Risk Factors), its first and last paragraph number, "
            "paragraph count and character count. Use this before "
            "read_filing_section to get the exact section_label. Other forms, such "
            "as 20-F and 8-K, return an error; use search_filing_text for them."
        ),
        "arguments_model": ListFilingSectionsArguments,
        "function": list_filing_sections,
    },
    "read_filing_section": {
        "description": (
            "Read one Item section of a 10-K or 10-Q in order, one page at a time. "
            "The paragraphs of the page are returned under evidence, each with its "
            "evidence_id, paragraph number, text and section_label. "
            "next_paragraph_number says where the next page starts; it is null when "
            "the section has been read to its end. Copy section_label exactly from "
            "list_filing_sections."
        ),
        "arguments_model": ReadFilingSectionArguments,
        "function": read_filing_section,
    },
}

# What the model is told about the tools: one dictionary per tool, built from the
# registry so nothing is written twice. The model reads only text, so the
# function is left out and the arguments model is turned into a JSON Schema,
# which lists each parameter with its type, its description and whether it is
# required. The three key names are the ones LangChain expects when the tools
# are bound to the model.
TOOL_SCHEMAS = [
    {
        "name": tool_name,
        "description": tool["description"],
        "parameters": tool["arguments_model"].model_json_schema(),
    }
    for tool_name, tool in TOOL_REGISTRY.items()
]


def run_tool(tool_name: str, arguments: dict) -> dict:
    """Run the tool the model asked for and return its result.

    tool_name and arguments come from the tool call in the model's reply. The
    three problems the model can fix by itself are returned under the "error"
    key instead of being raised: a tool name that does not exist, arguments that
    do not fit the tool, and a failed request to the SEC. The model reads the
    message and can call again with a different name or different arguments.

    The result is always a dictionary, in one of three shapes. The company in
    these examples is made up.

    1. The tool ran and found data: the tool's own keys, no "error" key. Each
       tool has different keys; this is search_companies:

           run_tool("search_companies", {"query": "example"})
           {
               "query": "example",
               "companies": [{"ticker": "EXMP", "title": "Example Holdings Corp"}],
           }

    2. The tool ran and found nothing: the same keys with an empty list, plus
       "error" written by the tool:

           run_tool("search_companies", {"query": "zzzzqq"})
           {
               "query": "zzzzqq",
               "companies": [],
               "error": "No company found. Try a different name or a ticker.",
           }

    3. The tool did not run or its request failed: only "error", written here:

           run_tool("get_stock_price", {"ticker": "EXMP"})
           {"error": "Unknown tool: get_stock_price"}

           run_tool("list_filings", {"ticker": "EXMP"})
           {"error": "Invalid arguments: Field required"}
    """
    # 1. Find the tool. The model writes the name as text, so it may not exist.
    if tool_name not in TOOL_REGISTRY:
        return {"error": f"Unknown tool: {tool_name}"}
    tool = TOOL_REGISTRY[tool_name]

    # 2. Check the arguments before the function sees them. model_validate
    # raises ValidationError for a missing, extra or wrongly typed argument;
    # only the first problem is reported to keep the message short.
    try:
        validated_arguments = tool["arguments_model"].model_validate(arguments)
    except ValidationError as error:
        return {"error": f"Invalid arguments: {error.errors()[0]['msg']}"}

    # 3. Call the function. model_dump turns the validated object back into a
    # dictionary, and ** passes each entry as a named argument, for example
    # {"ticker": "MSFT", "form": None} becomes list_filings(ticker="MSFT", form=None).
    try:
        return tool["function"](**validated_arguments.model_dump())
    except httpx.HTTPError as error:
        return {"error": f"SEC request failed: {error}"}
