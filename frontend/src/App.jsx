import { useState } from "react";
import DateNav from "./components/DateNav.jsx";
import RoomList from "./components/RoomList.jsx";
import BookingList from "./components/BookingList.jsx";
import FindSlotForm from "./components/FindSlotForm.jsx";

const FIRST_SEEDED_DAY = "2026-12-07";

export default function App() {
  const [date, setDate] = useState(FIRST_SEEDED_DAY);
  const [refreshKey, setRefreshKey] = useState(0);

  function handleBooked(bookedDate) {
    if (bookedDate) setDate(bookedDate);
    setRefreshKey((k) => k + 1);
  }

  return (
    <main>
      <header>
        <h1>RoomBook</h1>
        <DateNav date={date} onChange={setDate} />
      </header>
      <div className="layout">
        <div className="sidebar">
          <RoomList />
          <FindSlotForm initialDate={FIRST_SEEDED_DAY} onBooked={handleBooked} />
        </div>
        <BookingList date={date} refreshKey={refreshKey} />
      </div>
    </main>
  );
}
