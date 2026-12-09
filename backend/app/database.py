import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
engine = create_engine(os.environ["DATABASE_URL"], echo=True, hide_parameters=True)

if __name__ == "__main__":
    with engine.connect() as connection:
        result = connection.execute(text("SELECT current_database(), current_user"))
        database_name, database_username = result.one()
        print("Database:", database_name)
        print("User:", database_username)
