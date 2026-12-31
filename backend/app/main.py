from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agents.filing_agent.routes import filing_agent_router
from app.agents.filing_agent.thread_store import open_postgres_checkpointer
from app.constants.api import HEALTH_PATH
from app.exception_handlers import register_exception_handlers


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Keep the filing agent's threads in PostgreSQL while the application runs."""
    # Before yield: runs once at startup, before the first request is served.
    checkpoint_connection_pool = open_postgres_checkpointer()
    yield
    # After yield: runs once at shutdown.
    checkpoint_connection_pool.close()


app = FastAPI(lifespan=lifespan)
register_exception_handlers(app)
app.include_router(filing_agent_router)


@app.get(HEALTH_PATH)
def health_check():
    """Checks that the backend can respond to requests; does not check the SEC service."""
    return {"status": "ok"}
