"""Optional 61-second offline check. No seed data is bundled with the app."""
import json
import os
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from rescue.service import Rescue
from rescue.tms import Event, Unavailable


def test_full_feed(service):
    events = []
    with Path(os.environ["PILOT_EVENTS_PATH"]).open() as source:
        for line in source:
            row = json.loads(line)
            events.append(Event(row["ndr_id"], row["awb"], row["reason_code"]))
    assert len(events) == 2000
    service.tms.events["alpha"] = events
    service.tms.page = Mock(wraps=service.tms.page)
    with pytest.raises(Unavailable):
        service.feed.find("alpha", events[-1].awb)
    assert service.tms.page.call_count == 30
    with service.connect() as db:
        assert db.execute("SELECT count(*) FROM ndr_events").fetchone()["count"] == 1500

    time.sleep(60.1)
    resumed = Rescue(service.dsn, service.tms)
    match = resumed.feed.find("alpha", events[-1].awb)
    assert match["ndr_id"] == events[-1].ndr_id
    assert service.tms.page.call_count == 40
    with resumed.connect() as db:
        actual = db.execute("SELECT ndr_id, awb, reason FROM ndr_events").fetchall()
        assert {Event(**row) for row in actual} == set(events)
