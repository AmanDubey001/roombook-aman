from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
WORK_START = time(9, 30)
WORK_END = time(18, 30)
LUNCH_START = time(13, 0)
LUNCH_END = time(14, 0)

SLOT_STEP = timedelta(minutes=15)
CLEANING_BUFFER = timedelta(minutes=15)
CLEANING_THRESHOLD = timedelta(minutes=60)
MAX_LUNCH_MEETING = timedelta(minutes=30)
RESTRICTED_BOARD_ROOM = "Board Room"


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """True if the half-open time ranges [a_start, a_end) and [b_start, b_end) overlap."""
    return a_start < b_end and b_start < a_end


def find_available_slots(
    target_date: date,
    duration_minutes: int,
    room_bookings: list[tuple[datetime, datetime]],
    attendee_bookings: list[tuple[datetime, datetime]],
    limit: int = 3,
) -> list[tuple[datetime, datetime]]:
    """Return the earliest valid IST slots on target_date satisfying all office rules."""
    if target_date.weekday() >= 5:
        return []

    duration = timedelta(minutes=duration_minutes)
    day_start = datetime.combine(target_date, WORK_START)
    day_end = datetime.combine(target_date, WORK_END)
    lunch_start = datetime.combine(target_date, LUNCH_START)
    lunch_end = datetime.combine(target_date, LUNCH_END)

    room_occupied = [
        (
            start,
            end + CLEANING_BUFFER if (end - start) > CLEANING_THRESHOLD else end,
        )
        for start, end in room_bookings
    ]
    slot_room_duration = (
        duration + CLEANING_BUFFER if duration > CLEANING_THRESHOLD else duration
    )

    slots: list[tuple[datetime, datetime]] = []
    candidate = day_start
    while candidate + duration <= day_end:
        slot_end = candidate + duration
        slot_room_end = candidate + slot_room_duration

        lunch_conflict = duration > MAX_LUNCH_MEETING and overlaps(
            candidate, slot_end, lunch_start, lunch_end
        )
        room_conflict = any(
            overlaps(candidate, slot_room_end, r_start, r_end)
            for r_start, r_end in room_occupied
        )
        attendee_conflict = any(
            overlaps(candidate, slot_end, a_start, a_end)
            for a_start, a_end in attendee_bookings
        )

        if not lunch_conflict and not room_conflict and not attendee_conflict:
            slots.append((candidate.replace(tzinfo=IST), slot_end.replace(tzinfo=IST)))
            if len(slots) >= limit:
                break

        candidate += SLOT_STEP

    return slots
