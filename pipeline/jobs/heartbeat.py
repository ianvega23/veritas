"""M0 heartbeat: writes a timestamp row so we can prove scheduled jobs run in the cloud."""

import os
import urllib.request

import structlog

from veritas import db

log = structlog.get_logger()


def run() -> None:
    with db.connect() as conn:
        conn.execute("insert into heartbeat default values")
    log.info("heartbeat_written")
    url = os.environ.get("HEARTBEAT_URL")  # Better Stack heartbeat monitor
    if url:
        urllib.request.urlopen(url, timeout=10)  # noqa: S310


if __name__ == "__main__":
    run()
