"""Application routes and public upstream API addresses; no credentials belong here."""

HEALTH_PATH = "/health"

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
SEC_COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_COMPANY_SUBMISSIONS_URL_TEMPLATE = (
    "https://data.sec.gov/submissions/CIK{central_index_key:010d}.json"
)
SEC_SUBMISSIONS_FILE_URL_TEMPLATE = "https://data.sec.gov/submissions/{file_name}"
SEC_COMPANY_FACTS_URL_TEMPLATE = (
    "https://data.sec.gov/api/xbrl/companyfacts/CIK{central_index_key:010d}.json"
)
SEC_ARCHIVES_BASE_URL = "https://www.sec.gov/Archives/edgar/data"

FILING_AGENT_PATH = "/api/filing-agent/questions"
FILING_AGENT_STREAM_PATH = FILING_AGENT_PATH + "/stream"
FILING_AGENT_RUNS_PATH = "/api/filing-agent/runs"
FILING_AGENT_RUN_PATH = FILING_AGENT_RUNS_PATH + "/{run_identifier}"
FILING_AGENT_CONVERSATIONS_PATH = "/api/filing-agent/conversations"
FILING_AGENT_CONVERSATION_PATH = (
    FILING_AGENT_CONVERSATIONS_PATH + "/{thread_identifier}"
)
