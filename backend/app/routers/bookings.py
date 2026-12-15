from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Booking, Room, User
from ..schemas import BookingIn, BookingOut

router = APIRouter(prefix="/bookings", tags=["bookings"])


@router.get("", response_model=list[BookingOut])
def list_bookings(
    date: date | None = None,
    room_id: int | None = None,
    db: Session = Depends(get_db),
):
    query = (
        select(Booking)
        .options(selectinload(Booking.attendees), selectinload(Booking.room))
        .order_by(Booking.start)
    )
    if date is not None:
        day_start = datetime.combine(date, time.min)
        query = query.where(Booking.start >= day_start, Booking.start < day_start + timedelta(days=1))
    if room_id is not None:
        query = query.where(Booking.room_id == room_id)
    return db.scalars(query).all()


@router.post("", response_model=BookingOut, status_code=201)
def create_booking(payload: BookingIn, db: Session = Depends(get_db)):
    # Acquire a write/row lock before checking overlaps so concurrent requests serialize.
    if db.bind is not None and db.bind.dialect.name == "sqlite":
        if not db.in_transaction():
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        room = db.get(Room, payload.room_id)
    else:
        room = db.scalars(
            select(Room).where(Room.id == payload.room_id).with_for_update()
        ).first()

    if room is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="Room not found")
    if db.get(User, payload.creator_id) is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="Creator not found")

    attendee_ids = set(payload.attendee_ids)
    attendees = db.scalars(select(User).where(User.id.in_(attendee_ids))).all()
    if len(attendees) != len(attendee_ids):
        db.rollback()
        raise HTTPException(status_code=400, detail="Unknown attendee")

    conflict = db.scalars(
        select(Booking).where(
            Booking.room_id == room.id,
            Booking.start < payload.end,
            Booking.end > payload.start,
        )
    ).first()
    if conflict is not None:
        db.rollback()
        raise HTTPException(status_code=409, detail="Room is already booked for that time")

    booking = Booking(
        room_id=room.id,
        creator_id=payload.creator_id,
        title=payload.title,
        start=payload.start,
        end=payload.end,
        attendees=list(attendees),
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking
