from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Booking, Room, User
from ..scheduling import (
    CLEANING_BUFFER,
    RESTRICTED_BOARD_ROOM,
    WORK_END,
    WORK_START,
    find_available_slots,
)
from ..schemas import RoomIn, RoomOut, SuggestIn, SuggestOut, SuggestSlotOut

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.get("", response_model=list[RoomOut])
def list_rooms(db: Session = Depends(get_db)):
    return db.scalars(select(Room).order_by(Room.id)).all()


@router.get("/{room_id}", response_model=RoomOut)
def get_room(room_id: int, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return room


@router.post("", response_model=RoomOut, status_code=201)
def create_room(payload: RoomIn, db: Session = Depends(get_db)):
    room = Room(name=payload.name, capacity=payload.capacity)
    db.add(room)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A room with that name already exists")
    return room


@router.post("/{room_id}/suggest", response_model=SuggestOut)
def suggest_slots(room_id: int, payload: SuggestIn, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")

    requester = db.get(User, payload.requester_id)
    if requester is None:
        raise HTTPException(status_code=404, detail="Requester not found")

    attendee_ids = set(payload.attendee_ids)
    if attendee_ids:
        found_ids = set(db.scalars(select(User.id).where(User.id.in_(attendee_ids))).all())
        if len(found_ids) != len(attendee_ids):
            raise HTTPException(status_code=400, detail="Unknown attendee")

    if requester.role == "intern" and room.name == RESTRICTED_BOARD_ROOM:
        raise HTTPException(status_code=403, detail="Interns cannot book the Board Room")

    if payload.date.weekday() >= 5:
        return SuggestOut(slots=[])

    day_start = datetime.combine(payload.date, WORK_START)
    day_end = datetime.combine(payload.date, WORK_END)

    room_bookings = db.execute(
        select(Booking.start, Booking.end).where(
            Booking.room_id == room.id,
            Booking.start < day_end,
            Booking.end > day_start - CLEANING_BUFFER,
        )
    ).all()

    attendee_bookings = []
    if attendee_ids:
        attendee_bookings = db.execute(
            select(Booking.start, Booking.end)
            .join(Booking.attendees)
            .where(
                User.id.in_(attendee_ids),
                Booking.start < day_end,
                Booking.end > day_start,
            )
        ).all()

    slots = find_available_slots(
        target_date=payload.date,
        duration_minutes=payload.duration_minutes,
        room_bookings=room_bookings,
        attendee_bookings=attendee_bookings,
    )
    return SuggestOut(slots=[SuggestSlotOut(start=start, end=end) for start, end in slots])
