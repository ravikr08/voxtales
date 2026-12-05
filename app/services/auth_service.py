"""Firestore-backed usage counters keyed by Firebase UID."""
from app.services.firebase_service import increment_usage


def add_tokens(uid: str, tokens: int):
    increment_usage(uid, tokens=max(0, int(tokens)))


def increment_stories(uid: str):
    increment_usage(uid, stories=1)


def increment_narrations(uid: str):
    increment_usage(uid, narrations=1)
