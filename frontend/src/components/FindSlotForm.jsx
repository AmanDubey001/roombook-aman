import { useEffect, useState } from "react";
import { createBooking, getRooms, getUsers, suggestSlots } from "../api.js";
import { formatTime } from "../dates.js";

const DURATIONS = Array.from({ length: 16 }, (_, i) => (i + 1) * 15);

export default function FindSlotForm({ initialDate, onBooked }) {
  const [rooms, setRooms] = useState([]);
  const [users, setUsers] = useState([]);
  const [loadingMeta, setLoadingMeta] = useState(true);
  const [metaError, setMetaError] = useState(null);

  const [roomId, setRoomId] = useState("");
  const [requesterId, setRequesterId] = useState("");
  const [attendeeIds, setAttendeeIds] = useState([]);
  const [duration, setDuration] = useState(45);
  const [date, setDate] = useState(initialDate);
  const [title, setTitle] = useState("");

  const [searching, setSearching] = useState(false);
  const [bookingStart, setBookingStart] = useState(null);
  const [slots, setSlots] = useState([]);
  const [hasSearched, setHasSearched] = useState(false);
  const [activeQuery, setActiveQuery] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoadingMeta(true);
    setMetaError(null);
    Promise.all([getRooms(), getUsers()])
      .then(([loadedRooms, loadedUsers]) => {
        if (cancelled) return;
        setRooms(loadedRooms);
        setUsers(loadedUsers);
        if (loadedRooms.length > 0) setRoomId(String(loadedRooms[0].id));
        if (loadedUsers.length > 0) setRequesterId(String(loadedUsers[0].id));
      })
      .catch((err) => {
        if (!cancelled) setMetaError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoadingMeta(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function resetResults() {
    setSlots([]);
    setHasSearched(false);
    setActiveQuery(null);
    setError(null);
    setNotice(null);
  }

  function toggleAttendee(id) {
    resetResults();
    setAttendeeIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  }

  async function handleSearch(e) {
    e.preventDefault();
    if (!roomId || !requesterId || !date) return;

    const query = {
      roomId: Number(roomId),
      requesterId: Number(requesterId),
      attendeeIds: [...attendeeIds],
      duration: Number(duration),
      date,
    };

    setSearching(true);
    setError(null);
    setNotice(null);
    setSlots([]);
    setHasSearched(false);

    try {
      const res = await suggestSlots(query.roomId, {
        requester_id: query.requesterId,
        attendee_ids: query.attendeeIds,
        duration_minutes: query.duration,
        date: query.date,
      });
      setSlots(res.slots);
      setActiveQuery(query);
      setHasSearched(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setSearching(false);
    }
  }

  async function handleBook(slot) {
    if (!activeQuery) return;
    setBookingStart(slot.start);
    setError(null);
    setNotice(null);

    const roomName =
      rooms.find((r) => r.id === activeQuery.roomId)?.name || "Room";
    const bookingTitle = title.trim() || "Meeting";

    try {
      await createBooking({
        room_id: activeQuery.roomId,
        creator_id: activeQuery.requesterId,
        title: bookingTitle,
        attendee_ids: activeQuery.attendeeIds,
        start: slot.start,
        end: slot.end,
      });
      setNotice(
        `Booked ${roomName} for ${formatTime(slot.start)}–${formatTime(slot.end)}.`
      );
      setSlots([]);
      setHasSearched(false);
      onBooked?.(activeQuery.date);
    } catch (err) {
      if (err.status === 409) {
        onBooked?.(activeQuery.date);
        try {
          const refreshed = await suggestSlots(activeQuery.roomId, {
            requester_id: activeQuery.requesterId,
            attendee_ids: activeQuery.attendeeIds,
            duration_minutes: activeQuery.duration,
            date: activeQuery.date,
          });
          setSlots(refreshed.slots);
          setHasSearched(true);
          setError(
            refreshed.slots.length > 0
              ? "That slot was just taken by someone else. Showing updated suggestions."
              : "That slot was just taken by someone else, and no other slots remain."
          );
        } catch (refreshErr) {
          setSlots([]);
          setError(
            `That slot was taken by someone else (${refreshErr.message}).`
          );
        }
      } else {
        setError(err.message);
      }
    } finally {
      setBookingStart(null);
    }
  }

  return (
    <section className="card find-slot">
      <h2>Find a slot</h2>
      {loadingMeta && <p className="muted">Loading rooms and users…</p>}
      {metaError && <p className="error">{metaError}</p>}

      {!loadingMeta && !metaError && (
        <form onSubmit={handleSearch} className="slot-form">
          <div className="field">
            <label htmlFor="slot-room">Room</label>
            <select
              id="slot-room"
              value={roomId}
              onChange={(e) => {
                setRoomId(e.target.value);
                resetResults();
              }}
            >
              {rooms.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} (seats {r.capacity})
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor="slot-requester">Booked by</label>
            <select
              id="slot-requester"
              value={requesterId}
              onChange={(e) => {
                setRequesterId(e.target.value);
                resetResults();
              }}
            >
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.role})
                </option>
              ))}
            </select>
          </div>

          <div className="field-row">
            <div className="field">
              <label htmlFor="slot-duration">Duration</label>
              <select
                id="slot-duration"
                value={duration}
                onChange={(e) => {
                  setDuration(Number(e.target.value));
                  resetResults();
                }}
              >
                {DURATIONS.map((mins) => (
                  <option key={mins} value={mins}>
                    {mins} min
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="slot-date">Date</label>
              <input
                id="slot-date"
                type="date"
                value={date}
                onChange={(e) => {
                  setDate(e.target.value);
                  resetResults();
                }}
                required
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="slot-title">Title (optional)</label>
            <input
              id="slot-title"
              type="text"
              value={title}
              maxLength={200}
              placeholder="Meeting"
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>

          <fieldset className="attendees-fieldset">
            <legend>Attendees</legend>
            <div className="attendees-list">
              {users.map((u) => (
                <label key={u.id} className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={attendeeIds.includes(u.id)}
                    onChange={() => toggleAttendee(u.id)}
                  />
                  <span>
                    {u.name} <span className="muted">({u.role})</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <button type="submit" disabled={searching || bookingStart !== null}>
            {searching ? "Finding slots…" : "Find slots"}
          </button>
        </form>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="success" role="status">
          {notice}
        </p>
      )}

      {hasSearched && !searching && (
        <div className="suggestions">
          <h3>Suggested slots</h3>
          {slots.length === 0 ? (
            <p className="muted">No available slots for this selection.</p>
          ) : (
            <ul className="slot-list">
              {slots.map((slot) => (
                <li key={slot.start} className="slot-item">
                  <span className="time">
                    {formatTime(slot.start)}–{formatTime(slot.end)} IST
                  </span>
                  <button
                    type="button"
                    disabled={bookingStart !== null}
                    onClick={() => handleBook(slot)}
                  >
                    {bookingStart === slot.start ? "Booking…" : "Book"}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
