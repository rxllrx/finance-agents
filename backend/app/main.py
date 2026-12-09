from fastapi import FastAPI

from app.agents.filing_agent.routes import filing_agent_router
from app.constants.api import HEALTH_PATH
from app.exception_handlers import register_exception_handlers

app = FastAPI()
register_exception_handlers(app)
app.include_router(filing_agent_router)


@app.get(HEALTH_PATH)
def health_check():
    """Checks that the backend can respond to requests; does not check the SEC service."""
    return {"status": "ok"}
