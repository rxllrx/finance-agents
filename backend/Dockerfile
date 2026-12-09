# Use a lightweight Python 3.11 environment as the base image.
FROM python:3.11-slim

# Create and use this directory inside the container.
WORKDIR /app/backend

# Copy the dependency list first so dependency installation can be
# reused when only application code changes.
# The build context must be the backend directory.
COPY requirements.txt .

# Install dependencies without keeping pip's download cache.
RUN python -m pip install --no-cache-dir -r requirements.txt

# Copy backend/app into /app/backend/app inside the image.
COPY app ./app

# Copy the Alembic configuration and migration scripts so
# `alembic upgrade head` and `alembic stamp head` can run in the container.
COPY alembic.ini .
COPY alembic ./alembic

# Start Uvicorn when the container starts.
# Load the FastAPI object named "app" from app/main.py.
# Listen on all network interfaces at port 8000 so other containers
# can connect. Development auto-reload is intentionally disabled.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
