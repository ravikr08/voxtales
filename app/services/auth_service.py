"""Firestore-backed usage counters keyed by VoxTales account ID."""
from app.services.firebase_service import increment_counters


def increment_stories(uid: str):
    increment_counters(uid, stories=1)


def increment_narrations(uid: str):
    increment_counters(uid, narrations=1)
