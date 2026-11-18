"""Single place for database access."""

import os

import psycopg


def connect() -> psycopg.Connection:
    """Open a connection using DATABASE_URL (never hard-code credentials)."""
    return psycopg.connect(os.environ["DATABASE_URL"])
