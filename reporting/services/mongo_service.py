"""Optional MongoDB auxiliary store for AI activity history.

Django ORM remains the authoritative store for users, datasets, analyses,
reports and conversations. This service only records a non-authoritative audit
trail of AI operations so the configured MongoDB deployment is used safely.
All reads and writes are scoped to the owning user and degrade gracefully when
MongoDB is unavailable or not configured.
"""
import logging
import threading
from datetime import datetime, timezone

from django.conf import settings

logger = logging.getLogger(__name__)

_client = None
_lock = threading.Lock()
COLLECTION = "ai_activity"


def _get_client():
    global _client
    uri = getattr(settings, "MONGO_DB", "")
    if not uri:
        return None
    if _client is not None:
        return _client
    with _lock:
        if _client is None:
            try:
                from pymongo import MongoClient

                _client = MongoClient(
                    uri,
                    serverSelectionTimeoutMS=getattr(settings, "MONGO_TIMEOUT_MS", 8000),
                )
                _client.admin.command("ping")
            except Exception:
                logger.warning("MongoDB initialisation failed; auxiliary history disabled")
                _client = None
    return _client


def is_available():
    client = _get_client()
    if client is None:
        return False
    try:
        client.admin.command("ping")
        return True
    except Exception:
        logger.warning("MongoDB ping failed; auxiliary history unavailable")
        return False


def record_event(event_type, user, dataset, summary, status):
    """Insert one owner-scoped AI activity event. Never raises to the caller."""
    client = _get_client()
    if client is None:
        return False
    try:
        database = client[getattr(settings, "MONGO_DB_NAME", "coalreport_ai")]
        database[COLLECTION].insert_one(
            {
                "user_id": str(user.pk),
                "username": user.username,
                "dataset_id": str(dataset.pk),
                "dataset_name": dataset.name,
                "event_type": event_type,
                "status": status,
                "summary": str(summary)[:500],
                "created_at": datetime.now(timezone.utc),
            }
        )
        return True
    except Exception:
        logger.warning("MongoDB event write failed (%s)", event_type)
        return False


def recent_events(user, limit=8, dataset_id=None):
    """Return recent events owned by ``user`` as plain dictionaries."""
    client = _get_client()
    if client is None:
        return []
    query = {"user_id": str(user.pk)}
    if dataset_id is not None:
        query["dataset_id"] = str(dataset_id)
    try:
        database = client[getattr(settings, "MONGO_DB_NAME", "coalreport_ai")]
        cursor = database[COLLECTION].find(query).sort("created_at", -1).limit(limit)
        events = []
        for doc in cursor:
            doc.pop("_id", None)
            created = doc.get("created_at")
            doc["created_at"] = created if created else None
            events.append(doc)
        return events
    except Exception:
        logger.warning("MongoDB event read failed")
        return []
