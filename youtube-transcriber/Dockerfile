FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    ffmpeg \
    wget \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download Whisper model (optional, speeds up first run)
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('large-v3', device='cpu', compute_type='int8')" || true

# Copy application code
COPY config.py database.py transcriber.py worker.py api.py ./

# Environment variables
ENV PYTHONUNBUFFERED=1
ENV PORT=8080

# Default command (can be overridden)
CMD ["python", "worker.py"]
