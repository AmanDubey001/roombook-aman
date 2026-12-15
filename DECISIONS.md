# Architecture & Design Decisions

## Other Problems Noticed in the Codebase (Task 1)

During initial codebase inspection, I noticed the following bugs, risks, and missing validations:

- **[High] Race condition / double booking on `POST /bookings`:** `create_booking` reads existing bookings into Python, checks `overlaps()`, and then inserts and commits. Concurrent requests can both pass the overlap check and double-book the same room. *(Addressed in PR 3.)*
- **[High] Timezone stripping without conversion in `BookingIn.normalise_datetime`:** `value.replace(tzinfo=None, second=0, microsecond=0)` drops any timezone offset instead of converting to `Asia/Kolkata` (IST). For example, `2026-12-07T10:00:00Z` is stored as `10:00` instead of `15:30` IST, and `BookingOut` serializes naive datetimes without `+05:30`.
- **[High] Missing business-rule enforcement on `POST /bookings`:** Direct calls to `POST /bookings` do not validate working hours (`09:30–18:30` IST, Mon–Fri), 15-minute grid alignment, duration bounds (`15–240` min, multiples of 15), room capacity (`len(attendees) <= room.capacity`), attendee double-booking across rooms, lunch-hour limits, cleaning buffers, or the Board Room restriction for `intern` users.
- **[Medium] Unbounded query in `create_booking`:** `select(Booking).where(Booking.room_id == room.id)` loads every historical and future booking for a room into memory instead of filtering overlapping candidates in SQL (`Booking.start < payload.end, Booking.end > payload.start`).
- **[Medium] No authentication or authorization:** `creator_id` and `requester_id` are trusted directly from request payloads with no session or identity check.
- **[Medium] `GET /bookings?date=...` misses multi-day bookings:** Filtering only by `Booking.start` within `[day_start, day_start + 1 day)` would miss any booking that started on a previous day and ended on the queried date (relevant only if multi-day bookings remain possible).
- **[Low/Medium] Frontend stale-response race in `BookingList.jsx`:** Rapidly changing dates with `SIMULATED_LATENCY_MS` enabled can cause an older, slower `GET /bookings` response to overwrite a newer date's list because there is no `AbortController` or cancellation check.
- **[Low] Schema lifecycle & cascade gaps:** `Base.metadata.create_all` in FastAPI lifespan will not migrate existing tables on schema changes; `booking_attendees.user_id` and `bookings` FKs lack explicit `ondelete` policies; `BookingIn` allows empty titles and does not ensure `creator_id` is in `attendee_ids`.
- **[Low] Fragile frontend time formatting:** `dates.js` `formatTime` uses `isoDateTime.slice(11, 16)`, which assumes fixed-format local strings and will not convert UTC offsets if another timezone is returned.

## Assumptions

- **Back-to-back bookings (Task 1):** Treated intervals as half-open `[start, end)`, changing `overlaps()` from `<=` to `<` so adjacent bookings sharing an endpoint (e.g. `10:00–11:00` and `11:00–12:00`) do not overlap.
- **Weekends in `/suggest` (Task 2):** Saturday and Sunday return `200 OK` with `{"slots": []}` rather than `422`, so UI date navigation across weekends degrades cleanly.
- **Requester vs. attendees in `/suggest` (Task 2):** Only `attendee_ids` are checked for cross-room conflicts ("No attendee has an overlapping booking in any room"), while `requester_id` is checked for existence and the `intern` / Board Room restriction. A requester who is also attending should be included in `attendee_ids`.
- **Restricted room rule (Task 2):** An `intern` requester requesting the `Board Room` receives `403 Forbidden` (`"Interns cannot book the Board Room"`) rather than an empty `slots: []` list, so the caller/UI can distinguish a permission denial from a fully booked day. An `intern` may still be listed in `attendee_ids` when a non-intern books the Board Room.
- **Cleaning buffer boundaries (Task 2):**
  - Only meetings strictly longer than 60 minutes require a 15-minute cleaning buffer after them, and the buffer applies to **room** occupancy only (attendees can still have back-to-back meetings in other rooms).
  - Both existing >60m bookings and candidate >60m slots enforce the 15-minute post-meeting buffer against other room bookings.
  - A >60m meeting ending at `13:00` (buffer `13:00–13:15`) or at `18:30` (buffer `18:30–18:45`) is allowed as long as the room has no conflicting booking during the buffer, because the lunch and working-hours rules govern **meeting** intervals rather than cleaning.
- **Timezone handling (Task 2):** `SuggestSlotOut` returns `+05:30` (IST) offsets, and `BookingIn.normalise_datetime` converts timezone-aware inputs to IST before storing naive IST datetimes so `/suggest` outputs can be posted directly to `POST /bookings`.

## Trade-offs

- **Scope of Task 1:** Kept `POST /bookings` validation unchanged in PR 1 (aside from fixing `overlaps()`) so existing starter behavior and tests remain intact, documenting the missing validations above rather than changing unrelated endpoints prematurely.
- **Grid scan vs. interval merging for `/suggest` (Task 2):** Used a 15-minute step scan across `09:30–18:30` (37 steps max, stopping at 3 matches) instead of interval-subtraction math. At most 37 candidates per day makes the scan trivial to read, maintain, and verify for all rules (lunch, buffers, attendee conflicts), at negligible CPU cost.
- **`POST /rooms/{room_id}/suggest` vs. modifying `POST /bookings` (Task 2):** Kept the 7 suggestion rules scoped to `/suggest` rather than retroactively rejecting lunch/cleaning/intern-board-room on `POST /bookings` so existing booking API expectations and seeded fixtures remain unaffected. (In a real system, `intern` / Board Room and cleaning buffers should be enforced on `POST /bookings` too.)
- **Fixed `+05:30` `timezone` vs. `ZoneInfo("Asia/Kolkata")` (Task 2):** Used `timezone(timedelta(hours=5, minutes=30))` instead of `ZoneInfo("Asia/Kolkata")` so tests and local runs never depend on OS/pip `tzdata` availability on Windows (India has no DST).
- **UI slot-taken recovery & requester selector (Task 4):**
  - Added an explicit **Booked by** (`requester_id`) dropdown alongside the **Attendees** checkboxes so a user can book on behalf of others and test the `intern` / Board Room restriction (`403`) directly in the UI.
  - On a `409 Conflict` when booking a suggested slot ("taken by someone else"), the UI refreshes the bookings list and automatically re-queries `/suggest` so remaining valid slots appear right away without manual re-submission.
  - Any form input change clears previously shown suggestions (`activeQuery`) so a user cannot accidentally book a slot computed for an earlier room/attendee/duration selection.
- **Double-booking guard (Task 3): dialect-aware pessimistic locking (`BEGIN IMMEDIATE` on SQLite, `SELECT ... FOR UPDATE` on `rooms` in PostgreSQL):**
  - *Why this approach:* It works consistently across both the default SQLite backend (including `pytest`) and PostgreSQL without requiring PostgreSQL-only extensions (`btree_gist`) or schema migrations. Locking the parent `Room` row in PostgreSQL serializes only bookings for the same room while letting bookings for different rooms proceed in parallel, and filtering conflicts directly in SQL (`Booking.start < payload.end, Booking.end > payload.start`) avoids loading historical bookings.
  - *Alternative rejected:* Using only a PostgreSQL `EXCLUDE USING gist (room_id WITH =, tsrange(start, end, '[)') WITH &&)` constraint leaves SQLite unprotected; using an in-memory Python `threading.Lock` fails across multiple server workers/containers.
  - *Where it stops working:*
    1. **SQLite multi-host / high write throughput:** `BEGIN IMMEDIATE` locks the entire SQLite database file, not just one room, so heavy writes across different rooms serialize behind `timeout=10.0` (and fail across machines or network filesystems).
    2. **PostgreSQL non-default isolation levels:** `SELECT ... FOR UPDATE` relies on PostgreSQL's default `READ COMMITTED` snapshot-per-statement semantics so the second transaction sees the first's newly committed booking; under `REPEATABLE READ` or `SERIALIZABLE`, a snapshot taken before the lock would miss it.
    3. **Out-of-band writers & multi-entity rules:** Any external script inserting directly into `bookings` without locking `rooms` first can bypass the guard, and future cross-room attendee conflict enforcement would need a PostgreSQL `EXCLUDE` constraint or ordered locking on users to prevent deadlocks.

## With More Time

- Add a PostgreSQL `EXCLUDE USING gist` constraint via Alembic migrations as defense-in-depth alongside row locking, and store UTC `TIMESTAMPTZ` in PostgreSQL while returning explicit `+05:30` offsets on `BookingOut` as well.
- Enforce core business rules (working hours, capacity, attendee conflicts, restricted rooms, cleaning buffers) consistently on `POST /bookings` in addition to `/suggest`.

## AI Usage

- Used Antigravity (Gemini) to inspect the starter repo, locate the `<=` boundary bug in `backend/app/scheduling.py`, draft tests, implement `find_available_slots` and `POST /rooms/{room_id}/suggest`, implement dialect-aware booking locking, and audit the codebase.
- **Where an initial AI-drafted expectation/code was wrong:**
  - In Task 2, the first draft of `test_suggest.py` used single long morning blocks (`09:30–13:00`, `09:30–18:00`) and expected slots immediately at `13:00` and `18:00` (and `17:15–18:00` on `2026-12-07` in the Board Room), overlooking >60m cleaning buffers and Asha's `17:30–18:30` Huddle booking in `seed.py`. Running `pytest` caught those mismatches.
  - In Task 3, the first draft of the concurrency test instantiated `TestClient(app)` inside each worker thread, causing FastAPI's `lifespan` (`Base.metadata.create_all` on `app.db.engine`) to run concurrently across 6 threads and crash with a SQLite access violation. Sharing a single `TestClient(app)` context while workers hit `POST /bookings` concurrently behind a `threading.Barrier` fixed the test harness properly.
  - In Task 4, `FindSlotForm` initially kept stale suggested slots visible across input edits; resetting results on input change and tracking `activeQuery` prevented booking against mismatched parameters.
