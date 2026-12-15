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

- **Back-to-back bookings:** Treated intervals as half-open `[start, end)`, changing `overlaps()` from `<=` to `<` so adjacent bookings sharing an endpoint (e.g. `10:00–11:00` and `11:00–12:00`) do not overlap.

## Trade-offs

- **Scope of Task 1:** Kept `POST /bookings` validation unchanged in PR 1 (aside from fixing `overlaps()`) so existing starter behavior and tests remain intact, documenting the missing validations above rather than changing unrelated endpoints prematurely.

## With More Time

- Convert timezone-aware incoming datetimes to `Asia/Kolkata` before storing (or store UTC `TIMESTAMPTZ` in PostgreSQL and convert at API boundaries) instead of stripping `tzinfo`.
- Add Alembic migrations and enforce core booking rules (working hours, capacity, attendee conflicts, restricted rooms) consistently in `POST /bookings` as well.

## AI Usage

- Used Antigravity (Gemini) to inspect the starter repo, locate the `<=` boundary bug in `backend/app/scheduling.py`, draft the regression test in `backend/tests/test_bookings.py`, and audit the codebase for the issue list above. All findings and code were verified directly against the source files and `pytest`.
