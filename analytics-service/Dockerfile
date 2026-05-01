# ./analytics-service/Dockerfile

FROM python:3.12-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# CRITICAL FIX: Add root to PYTHONPATH so gRPC imports work[cite: 1]
ENV PYTHONPATH="${PYTHONPATH}:/app"

EXPOSE 8003

# Start the application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003"]
