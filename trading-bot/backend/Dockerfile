FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-create jugaad-data cache dirs to prevent race-condition FileExistsError
RUN mkdir -p /root/.cache/nsehistory-stock /root/.cache/nsehistory-index

COPY . .

EXPOSE 8000
