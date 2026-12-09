from pydantic import BaseModel


class User(BaseModel):
    """The user a request runs as; saved runs are stored under this username."""

    username: str
