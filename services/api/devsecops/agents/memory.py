"""Versioned project memory. Only confirmed platform facts enter automatic ingestion."""

import hashlib
import json
from datetime import timedelta
from uuid import uuid4

from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from ..pipelines.state import now
from .contracts import Contract, redact
from .models import Document

COLLECTIONS = ("project_docs", "repository_config", "pipeline_logs", "build_history", "test_history",
               "security_findings", "advisories", "scanner_docs", "tool_docs", "verified_outcomes",
               "project_memory", "execution_memory", "decision_memory", "agent_task_memory")


class Ingest(Contract):
    collection: str = Field(pattern=r"^(project_docs|scanner_docs|tool_docs|advisories)$")
    title: str = Field(min_length=1, max_length=100, pattern=r"^[\w .:/-]+$")
    text: str = Field(min_length=1, max_length=7500)
    retention_days: int = Field(default=30, ge=1, le=90)


def chunks(content: str):
    clean = redact(content).strip()
    while clean:
        if len(clean) <= 1050:
            yield clean
            return
        end = max(clean.rfind(" ", 800, 1050), 950)
        yield clean[:end].strip()
        clean = clean[end:].lstrip()


def store_document(db, organization_id, project_id, collection, origin, content, source, retention_days=30):
    segments = list(chunks(content))
    if not segments:
        return
    revision = hashlib.sha256("\n".join(segments).encode()).hexdigest()
    for number, segment in enumerate(segments):
        db.execute(insert(Document).values(
            id=uuid4(), organization_id=organization_id, project_id=project_id, collection=collection,
            origin=origin, revision=revision, chunk=number, content=segment, source=source,
            expires_at=now() + timedelta(days=retention_days),
        ).on_conflict_do_nothing(index_elements=["organization_id", "project_id", "collection", "origin",
                                                 "revision", "chunk"]))
    return revision


def store_facts(db, job, evidence, retain_days):
    collections = {"finding": "security_findings", "report": "security_findings", "test": "test_history",
                   "log": "pipeline_logs", "stage": "build_history", "run": "execution_memory",
                   "detection": "repository_config"}
    for entry in evidence:
        category = collections.get(entry.source["kind"])
        if category:
            origin = f"{entry.source['kind']}:{entry.source.get('run_id', '')}:{entry.source['id']}"
            content = json.dumps(entry.facts, ensure_ascii=True, sort_keys=True)
            store_document(db, job.organization_id, job.project_id, category, origin, content, entry.source, retain_days)


def embedding_batch(db):
    return list(db.execute(select(Document.id, Document.content).where(
        Document.expires_at > now(), Document.embedding.is_(None),
    ).order_by(Document.created_at).limit(12)))


def save_vectors(db, rows, data):
    for row, vector in zip(rows, data["vectors"], strict=True):
        db.execute(text("UPDATE ai_documents SET embedding = CAST(:vector AS vector), embedding_model = :model "
                        "WHERE id = :id AND expires_at > now()"),
                   {"id": row.id, "vector": json.dumps(vector), "model": data["model"]})
