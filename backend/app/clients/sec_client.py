import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

from app.constants.api import (
    SEC_COMPANY_FACTS_URL_TEMPLATE,
    SEC_COMPANY_SUBMISSIONS_URL_TEMPLATE,
    SEC_COMPANY_TICKERS_URL,
    SEC_SUBMISSIONS_FILE_URL_TEMPLATE,
)

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


class SecConfigurationError(Exception):
    """No usable SEC request identity is configured."""


def _get_user_agent():
    """Reads SEC_USER_AGENT, which SEC requires on every request to identify the caller.

    Raises SecConfigurationError when it is empty, so routes can answer 503 instead of calling SEC anonymously.
    """
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent:
        raise SecConfigurationError("SEC_USER_AGENT is not configured")
    return user_agent


def _get_json(url):
    """Requests SEC JSON; request errors are raised as is."""
    response = httpx.get(url, headers={"User-Agent": _get_user_agent()}, timeout=30.0)
    response.raise_for_status()
    return response.json()


def _get_html_text(url):
    """Requests SEC HTML; request errors are raised as is."""
    response = httpx.get(url, headers={"User-Agent": _get_user_agent()}, timeout=30.0)
    response.raise_for_status()
    return response.text


def get_company_information(central_index_key):
    """Fetches company information and filing records."""
    return _get_json(
        SEC_COMPANY_SUBMISSIONS_URL_TEMPLATE.format(central_index_key=central_index_key)
    )


def get_company_submission_file(file_name):
    """Fetches an older submissions file listed in a company's filing metadata."""
    return _get_json(SEC_SUBMISSIONS_FILE_URL_TEMPLATE.format(file_name=file_name))


def get_company_tickers():
    """Downloads the complete SEC ticker-to-company mapping."""
    return _get_json(SEC_COMPANY_TICKERS_URL)


def get_filing_html(filing_url):
    """Downloads the original HTML of a filing's primary document."""
    return _get_html_text(filing_url)


def get_company_facts(central_index_key):
    """Fetches the company's structured financial data."""
    return _get_json(
        SEC_COMPANY_FACTS_URL_TEMPLATE.format(central_index_key=central_index_key)
    )

