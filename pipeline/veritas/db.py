"""Single place for database access."""

import os

import psycopg


def connect() -> psycopg.Connection:
    """Open a connection using DATABASE_URL (never hard-code credentials)."""
    # prepare_threshold=None: Supabase pooler (transaction mode) rejects prepared statements.
    return psycopg.connect(os.environ["DATABASE_URL"], prepare_threshold=None)
