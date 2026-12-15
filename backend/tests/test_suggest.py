def _suggest(client, room_id, *, requester_id=3, attendee_ids=None, duration=45, date="2026-12-07"):
    return client.post(
        f"/rooms/{room_id}/suggest",
        json={
            "requester_id": requester_id,
            "attendee_ids": [] if attendee_ids is None else attendee_ids,
            "duration_minutes": duration,
            "date": date,
        },
    )


def _book(client, room_id, start, end, *, creator_id=1, attendee_ids=None):
    res = client.post(
        "/bookings",
        json={
            "room_id": room_id,
            "creator_id": creator_id,
            "title": "Test",
            "attendee_ids": [creator_id] if attendee_ids is None else attendee_ids,
            "start": start,
            "end": end,
        },
    )
    assert res.status_code == 201


def test_suggest_board_room_matches_seeded_schedule(client):
    # Board Room has 09:30-13:00 and 15:00-17:00 (+15m cleaning until 17:15).
    # 13:00-14:00 is blocked for 45m lunch rule, and Asha (1) has 17:30-18:30 in Huddle,
    # so only 2 valid slots exist.
    res = _suggest(client, room_id=2, requester_id=3, attendee_ids=[1, 2], duration=45, date="2026-12-07")
    assert res.status_code == 200
    assert res.json()["slots"] == [
        {"start": "2026-12-07T14:00:00+05:30", "end": "2026-12-07T14:45:00+05:30"},
        {"start": "2026-12-07T14:15:00+05:30", "end": "2026-12-07T15:00:00+05:30"},
    ]


def test_suggest_open_day_starts_on_15min_grid(client):
    res = _suggest(client, room_id=1, requester_id=1, attendee_ids=[1], duration=30, date="2026-12-10")
    assert res.status_code == 200
    assert res.json()["slots"] == [
        {"start": "2026-12-10T09:30:00+05:30", "end": "2026-12-10T10:00:00+05:30"},
        {"start": "2026-12-10T09:45:00+05:30", "end": "2026-12-10T10:15:00+05:30"},
        {"start": "2026-12-10T10:00:00+05:30", "end": "2026-12-10T10:30:00+05:30"},
    ]


def test_suggest_weekend_returns_empty(client):
    for day in ("2026-12-05", "2026-12-06"):
        res = _suggest(client, room_id=1, requester_id=1, attendee_ids=[1], duration=30, date=day)
        assert res.status_code == 200
        assert res.json()["slots"] == []


def test_suggest_respects_working_hours_end(client):
    # Book 09:30-17:45 (>60m, so cleaning buffer runs 17:45-18:00).
    _book(client, 3, "2026-12-10T09:30:00", "2026-12-10T17:45:00")

    too_long = _suggest(client, room_id=3, requester_id=2, attendee_ids=[2], duration=45, date="2026-12-10")
    assert too_long.status_code == 200
    assert too_long.json()["slots"] == []

    fits = _suggest(client, room_id=3, requester_id=2, attendee_ids=[2], duration=30, date="2026-12-10")
    assert fits.status_code == 200
    assert fits.json()["slots"] == [
        {"start": "2026-12-10T18:00:00+05:30", "end": "2026-12-10T18:30:00+05:30"},
    ]


def test_suggest_checks_attendee_conflicts_in_other_rooms(client):
    # Focus Room (1) has 09:30-10:00 and 10:00-11:30 (+15m cleaning until 11:45).
    # Ben (2) is in Huddle (3) from 11:45-12:15, so Focus Room slots overlapping 11:45-12:15 are skipped.
    res = _suggest(client, room_id=1, requester_id=3, attendee_ids=[2], duration=45, date="2026-12-07")
    assert res.status_code == 200
    assert res.json()["slots"][0] == {
        "start": "2026-12-07T12:15:00+05:30",
        "end": "2026-12-07T13:00:00+05:30",
    }


def test_suggest_cleaning_buffer_after_existing_long_meeting(client):
    # Focus Room (1) has 10:00-11:30 (90m > 60m), so 11:30-11:45 is cleaning buffer.
    res = _suggest(client, room_id=1, requester_id=5, attendee_ids=[5], duration=15, date="2026-12-07")
    assert res.status_code == 200
    assert res.json()["slots"][0] == {
        "start": "2026-12-07T11:45:00+05:30",
        "end": "2026-12-07T12:00:00+05:30",
    }

    # A 60m booking does NOT require a cleaning buffer.
    _book(client, 3, "2026-12-10T09:30:00", "2026-12-10T10:30:00")
    res_60 = _suggest(client, room_id=3, requester_id=2, attendee_ids=[2], duration=15, date="2026-12-10")
    assert res_60.json()["slots"][0] == {
        "start": "2026-12-10T10:30:00+05:30",
        "end": "2026-12-10T10:45:00+05:30",
    }


def test_suggest_cleaning_buffer_for_candidate_long_meeting(client):
    # Huddle (3) on 2026-12-07 has 11:45-12:15. A 90m meeting starting at 10:15 (10:15-11:45)
    # needs 11:45-12:00 for cleaning, which collides with 11:45-12:15, so 10:15 must NOT be suggested.
    # Also test end-of-day: 17:00-18:30 (90m) is allowed when room is free after 18:30.
    res = _suggest(client, room_id=3, requester_id=5, attendee_ids=[5], duration=90, date="2026-12-07")
    assert res.status_code == 200
    assert res.json()["slots"] == [
        {"start": "2026-12-07T09:30:00+05:30", "end": "2026-12-07T11:00:00+05:30"},
        {"start": "2026-12-07T09:45:00+05:30", "end": "2026-12-07T11:15:00+05:30"},
        {"start": "2026-12-07T10:00:00+05:30", "end": "2026-12-07T11:30:00+05:30"},
    ]

    # Block 09:30-16:00 and 16:00-17:00 (60m, no cleaning buffer after 17:00).
    # 17:00-18:30 (90m) is allowed when the room is free after 18:30.
    _book(client, 3, "2026-12-10T09:30:00", "2026-12-10T16:00:00")
    _book(client, 3, "2026-12-10T16:00:00", "2026-12-10T17:00:00")
    eod = _suggest(client, room_id=3, requester_id=5, attendee_ids=[5], duration=90, date="2026-12-10")
    assert eod.json()["slots"] == [
        {"start": "2026-12-10T17:00:00+05:30", "end": "2026-12-10T18:30:00+05:30"},
    ]


def test_suggest_lunch_hour_rule(client):
    # Block morning cleanly up to 13:00 without spilling a cleaning buffer past 13:00.
    _book(client, 3, "2026-12-10T09:30:00", "2026-12-10T12:00:00")
    _book(client, 3, "2026-12-10T12:00:00", "2026-12-10T13:00:00")

    short_res = _suggest(client, room_id=3, requester_id=5, attendee_ids=[5], duration=30, date="2026-12-10")
    assert short_res.status_code == 200
    assert short_res.json()["slots"][0] == {
        "start": "2026-12-10T13:00:00+05:30",
        "end": "2026-12-10T13:30:00+05:30",
    }

    long_res = _suggest(client, room_id=3, requester_id=5, attendee_ids=[5], duration=45, date="2026-12-10")
    assert long_res.status_code == 200
    assert long_res.json()["slots"][0] == {
        "start": "2026-12-10T14:00:00+05:30",
        "end": "2026-12-10T14:45:00+05:30",
    }


def test_suggest_restricted_board_room_for_intern(client):
    forbidden = _suggest(client, room_id=2, requester_id=4, attendee_ids=[4], duration=30, date="2026-12-10")
    assert forbidden.status_code == 403

    other_room = _suggest(client, room_id=1, requester_id=4, attendee_ids=[4], duration=30, date="2026-12-10")
    assert other_room.status_code == 200
    assert len(other_room.json()["slots"]) == 3

    manager_with_intern = _suggest(client, room_id=2, requester_id=3, attendee_ids=[4], duration=30, date="2026-12-10")
    assert manager_with_intern.status_code == 200
    assert len(manager_with_intern.json()["slots"]) == 3


def test_suggest_validation_and_not_found(client):
    assert _suggest(client, room_id=99, requester_id=1, date="2026-12-10").status_code == 404
    assert _suggest(client, room_id=1, requester_id=99, date="2026-12-10").status_code == 404
    assert _suggest(client, room_id=1, requester_id=1, attendee_ids=[99], date="2026-12-10").status_code == 400
    assert _suggest(client, room_id=1, requester_id=1, duration=20, date="2026-12-10").status_code == 422
    assert _suggest(client, room_id=1, requester_id=1, duration=0, date="2026-12-10").status_code == 422
    assert _suggest(client, room_id=1, requester_id=1, duration=255, date="2026-12-10").status_code == 422
