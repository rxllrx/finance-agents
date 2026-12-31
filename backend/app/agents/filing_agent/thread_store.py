from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from app.agents.filing_agent import graph
from app.database import engine


def open_postgres_checkpointer() -> ConnectionPool[Connection[DictRow]]:
    """Make the graph keep its threads in PostgreSQL, and return the pool to close at shutdown.

    Until this runs, the graph keeps threads in memory (graph.checkpointer),
    which is what the offline tests and the evaluation scripts use.
    """
    # Step 1: the database address without SQLAlchemy's driver name. psycopg,
    # which the checkpointer uses directly, accepts only the plain
    # "postgresql://" scheme. hide_password=False keeps the real password;
    # never print or log this string.
    checkpoint_connection_string = engine.url.set(
        drivername="postgresql"
    ).render_as_string(hide_password=False)
    # Step 2: a pool of database connections for the checkpointer. The three
    # settings are the ones the checkpointer requires of every connection.
    checkpoint_connection_pool: ConnectionPool[Connection[DictRow]] = ConnectionPool(
        checkpoint_connection_string,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
    # Step 3: the checkpointer that keeps the threads in PostgreSQL.
    postgres_checkpointer = PostgresSaver(checkpoint_connection_pool)
    # Step 4: creates the checkpointer's own tables on first use; does nothing
    # when they already exist.
    postgres_checkpointer.setup()
    # build_graph reads graph.checkpointer each time it compiles the graph, so
    # every request after this line uses the PostgreSQL checkpointer.
    graph.checkpointer = postgres_checkpointer
    return checkpoint_connection_pool
