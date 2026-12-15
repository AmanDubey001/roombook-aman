from concurrent.futures import ThreadPoolExecutor
import threading

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_db
from app.main import app
from app.seed import seed


def test_list_bookings_for_date(client):
    res = client.get("/bookings", params={"date": "2026-12-07"})
    assert res.status_code == 200
    bookings = res.json()
    assert len(bookings) == 8
    starts = [b["start"] for b in bookings]
    assert starts == sorted(starts)


def test_list_bookings_for_room(client):
    res = client.get("/bookings", params={"date": "2026-12-07", "room_id": 3})
    assert [b["title"] for b in res.json()] == ["Standup sync", "Retro"]


def test_create_booking(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 2,
            "title": "Pairing",
            "attendee_ids": [2, 6],
            "start": "2026-12-07T15:00:00",
            "end": "2026-12-07T15:30:00",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["room"]["name"] == "Huddle"
    assert {a["name"] for a in body["attendees"]} == {"Ben", "Farah"}


def test_overlapping_booking_is_rejected(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 1,
            "creator_id": 1,
            "attendee_ids": [1],
            "start": "2026-12-07T10:30:00",
            "end": "2026-12-07T11:00:00",
        },
    )
    assert res.status_code == 409


def test_end_must_be_after_start(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 1,
            "creator_id": 1,
            "start": "2026-12-07T11:00:00",
            "end": "2026-12-07T10:00:00",
        },
    )
    assert res.status_code == 422


def test_unknown_room(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 99,
            "creator_id": 1,
            "start": "2026-12-07T10:00:00",
            "end": "2026-12-07T11:00:00",
        },
    )
    assert res.status_code == 404


def test_unknown_attendee(client):
    res = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 1,
            "attendee_ids": [42],
            "start": "2026-12-07T15:00:00",
            "end": "2026-12-07T15:30:00",
        },
    )
    assert res.status_code == 400


def test_back_to_back_bookings_allowed(client):
    first = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 1,
            "title": "First",
            "attendee_ids": [1],
            "start": "2026-12-10T10:00:00",
            "end": "2026-12-10T11:00:00",
        },
    )
    assert first.status_code == 201

    after = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 2,
            "title": "Immediately after",
            "attendee_ids": [2],
            "start": "2026-12-10T11:00:00",
            "end": "2026-12-10T12:00:00",
        },
    )
    assert after.status_code == 201

    before = client.post(
        "/bookings",
        json={
            "room_id": 3,
            "creator_id": 5,
            "title": "Immediately before",
            "attendee_ids": [5],
            "start": "2026-12-10T09:30:00",
            "end": "2026-12-10T10:00:00",
        },
    )
    assert before.status_code == 201


def test_concurrent_overlapping_bookings_allow_only_one(tmp_path):
    db_file = tmp_path / "concurrent.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 10.0},
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with TestSession() as db:
        seed(db)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    workers = 6
    barrier = threading.Barrier(workers)

    try:
        with TestClient(app) as c:
            def attempt(idx: int):
                # Mix identical and partially overlapping slots on the same room.
                start = "2026-12-10T10:00:00" if idx % 2 == 0 else "2026-12-10T10:30:00"
                end = "2026-12-10T11:00:00" if idx % 2 == 0 else "2026-12-10T11:30:00"
                barrier.wait(timeout=5)
                return c.post(
                    "/bookings",
                    json={
                        "room_id": 3,
                        "creator_id": 1,
                        "title": f"Race {idx}",
                        "attendee_ids": [1],
                        "start": start,
                        "end": end,
                    },
                ).status_code

            with ThreadPoolExecutor(max_workers=workers) as pool:
                statuses = list(pool.map(attempt, range(workers)))
            assert statuses.count(201) == 1
            assert statuses.count(409) == workers - 1

            bookings = c.get("/bookings", params={"date": "2026-12-10", "room_id": 3}).json()
            assert len(bookings) == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
