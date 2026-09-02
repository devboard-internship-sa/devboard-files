# File management microservice

File management microservice for the DevBoard platform, built with FastAPI, PostgreSQL (via async SQLAlchemy), and MinIO (S3-compatible object storage).

---

## Requirements & setup

Follow these steps to set up and run the service locally on a new machine.

### 1. Create and activate a virtual environment

```bash
# Create virtual environment
python -m venv venv

# Activate on Linux / macOS
source venv/bin/activate

# Activate on Windows (CMD)
venv\Scripts\activate.bat

# Activate on Windows (PowerShell)
venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

---

## Environment configuration

### 1. Copy the environment file

```bash
cp .env.example .env
```

### 2. Update `.env`

Configure the required environment variables for the service, including the MinIO connection settings and any other required configuration values.

---

## Running the server

Start the application with Uvicorn:

```bash
uvicorn app.main:app --reload --port 8001
```

The API will be accessible at `http://127.0.0.1:8001`.

Interactive API docs (Swagger UI) will be available at `http://127.0.0.1:8001/docs`.
