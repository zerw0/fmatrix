FROM python:3.14-slim AS application

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data

WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

# Copy application code
COPY *.py ./
COPY bot_commands/ ./bot_commands/

# Create data directory for SQLite database
RUN groupadd --gid 10001 fmatrix \
    && useradd --uid 10001 --gid fmatrix --no-create-home fmatrix \
    && install -d -o fmatrix -g fmatrix /data

# Run the bot
USER 10001:10001
CMD ["python", "main.py"]

FROM application AS test
COPY tests/ ./tests/
RUN python -m unittest discover -s tests -v && python -m pip check

FROM application AS production
