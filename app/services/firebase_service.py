"""Firestore Admin client for VoxTales.

Cloud Run uses Application Default Credentials from its attached runtime
service account. No service-account JSON key is required.
"""
from __future__ import annotations

import os
from functools import lru_cache

import firebase_admin
from firebase_admin import credentials, firestore

PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID") or os.getenv(
    "GOOGLE_CLOUD_PROJECT", "gen-lang-client-0767140209"
)
DATABASE_ID = os.getenv(
    "FIRESTORE_DATABASE_ID",
    "ai-studio-c108685d-d127-43d0-b0ca-2529134aa0f9",
)


@lru_cache(maxsize=1)
def get_firebase_app():
    try:
        return firebase_admin.get_app()
    except ValueError:
        return firebase_admin.initialize_app(
            credentials.ApplicationDefault(),
            {"projectId": PROJECT_ID},
        )


@lru_cache(maxsize=1)
def get_db():
    return firestore.client(app=get_firebase_app(), database_id=DATABASE_ID)
