"""Collector service: one endpoint per source check, called by n8n. No AI, no secrets except the database URL.

    POST /collect {"run_id": 3, "source_id": 5}   -> the source's summary (status, new and amended documents, errors)
    POST /preview {"method": "rss", "url": "...", "config": {}}   -> the items found and sample text; saves nothing
    GET  /health
"""
import os
from typing import Literal

import psycopg
from fastapi import FastAPI
from pydantic import BaseModel

from collector import collect, preview

app = FastAPI(title="Regulatory change tracker: collector")
DATABASE_URL = os.environ["DATABASE_URL"]


class CollectRequest(BaseModel):
    run_id: int
    source_id: int | None = None      # None: no source was due; answer "none" so the run still finishes


class PreviewRequest(BaseModel):
    method: Literal["rss", "json_api", "html_index", "html_page"]
    url: str
    config: dict = {}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/collect")
def collect_source(req: CollectRequest):
    if req.source_id is None:
        return {"source_id": None, "code": None, "status": "none", "items_seen": 0, "new_docs": 0, "amended_docs": 0, "item_errors": [], "error": None}
    with psycopg.connect(DATABASE_URL) as conn:
        return collect(conn, req.source_id, req.run_id)


@app.post("/preview")
def preview_source(req: PreviewRequest):
    if not req.url.startswith(("http://", "https://")):
        return {"ok": False, "items": [], "samples": [], "error": "The URL must start with http:// or https://"}
    return preview(req.method, req.url, req.config)
