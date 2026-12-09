"""Single local user: this project has no sign-in.

Every request runs as one fixed user, so the saved runs of the filing agent
still have an owner. To add real accounts, replace get_current_active_user
with a FastAPI dependency that identifies the user from the request.
"""

from app.schemas.auth.models import User

LOCAL_USERNAME = "local"


def get_current_active_user() -> User:
    """Return the fixed local user; nothing is read from the request."""
    return User(username=LOCAL_USERNAME)
