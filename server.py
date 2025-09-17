"""
Shim module so you can run:
    uvicorn server:app --reload --port 8000

It simply re-exports the FastAPI `app` from `src.server`.
"""

from src.server import app  # noqa: F401


