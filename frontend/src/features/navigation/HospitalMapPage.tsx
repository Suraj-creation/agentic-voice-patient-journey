import {
  Accessibility, ArrowDown, ArrowLeft, ArrowRight, Building2, CalendarDays,
  ClipboardCheck, Clock3, Crosshair, DoorOpen, FlaskConical, Footprints, MapPin,
  Pill, ReceiptText, RefreshCw, Search, Stethoscope, X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "@/api/client";
import { BrandMark } from "@/components/common/BrandMark";
import { useLoad } from "@/lib/useLoad";
import type { MapDoctor, MapFloor, MapRoom, MapSlot } from "@/types/hospitalMap";

import "./hospitalMap.css";

const CATEGORIES = {
  arrival: "Desks & check-in",
  consultation: "Consultations",
  diagnostics: "Diagnostics",
  services: "Patient services",
  care: "Specialist care",
};

const VISIT_STOPS = [
  { label: "Check in", code: "A-003", icon: ClipboardCheck },
  { label: "Cardiology consult", code: "A-204", icon: Stethoscope },
  { label: "Give a sample", code: "B-002", icon: FlaskConical },
  { label: "Pay a bill", code: "A-012", icon: ReceiptText },
  { label: "Pick up medicine", code: "A-011", icon: Pill },
  { label: "Arrange follow-up", code: "D-302", icon: CalendarDays },
];

function dateInZone(timezone: string) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  return ["year", "month", "day"]
    .map((part) => parts.find(({ type }) => type === part)?.value)
    .join("-");
}

function Availability({ doctor, timezone }: { doctor: MapDoctor; timezone: string }) {
  const today = dateInZone(timezone);
  const [date, setDate] = useState(today);
  const [slots, setSlots] = useState<MapSlot[] | null>(null);
  const [checked, setChecked] = useState<Date | null>(null);
  const [error, setError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const time = new Intl.DateTimeFormat("en-IN", {
    timeZone: timezone, hour: "numeric", minute: "2-digit", hour12: true,
  });

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    async function checkSlots() {
      try {
        if (!document.hidden) {
          const result = await api.hospitalMap.slots(doctor.id, date, controller.signal);
          if (controller.signal.aborted) return;
          setSlots(result);
          setChecked(new Date());
          setError(false);
        }
      } catch {
        if (controller.signal.aborted) return;
        setError(true);
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(checkSlots, 20_000);
      }
    }
    void checkSlots();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [date, doctor.id, refresh]);

  return (
    <section className="wayfinding-availability" aria-labelledby="open-times">
      <h3 id="open-times"><Clock3 size={17} aria-hidden="true" /> Open appointment times</h3>
      <div className="wayfinding-slot-controls">
        <label>
          <span>Appointment date</span>
          <input type="date" value={date} min={today} onChange={(event) => {
            if (!event.target.value || event.target.value < today) return;
            setSlots(null);
            setChecked(null);
            setError(false);
            setDate(event.target.value);
          }} />
        </label>
        <button type="button" onClick={() => setRefresh((value) => value + 1)}
          className="wayfinding-icon" aria-label="Refresh available times" title="Refresh available times">
          <RefreshCw size={17} aria-hidden="true" />
        </button>
      </div>
      <div aria-live="polite" className="wayfinding-slot-status">
        {error ? (
          <p>Availability is temporarily unavailable. Refresh to try again.</p>
        ) : slots === null ? (
          <p>Checking open times…</p>
        ) : slots.length === 0 ? (
          <p>No open times on this date. Select another day.</p>
        ) : (
          <ul className="wayfinding-slots" aria-label="Available times in hospital local time">
            {slots.map((slot) => (
              <li key={slot.scheduled_at} title={`${slot.duration_minutes} minutes`}>
                {time.format(new Date(slot.scheduled_at))}
              </li>
            ))}
          </ul>
        )}
      </div>
      {checked && !error && <p className="wayfinding-caption">
        Hospital time · Checked {time.format(checked)}
      </p>}
      <Link className="wayfinding-book" to={`/patient/appointments/book?doctorId=${doctor.id}`}>
        Book an appointment <ArrowRight size={16} aria-hidden="true" />
      </Link>
    </section>
  );
}

function RoomDetails({ room, floor, timezone }: { room: MapRoom; floor: MapFloor; timezone: string }) {
  const [selectedDoctor, setSelectedDoctor] = useState(room.doctors[0]?.id);
  const doctor = room.doctors.find((item) => item.id === selectedDoctor);
  return (
    <>
      <div className="wayfinding-room-heading">
        <span className={`wayfinding-code is-${room.category}`}>{room.code}</span>
        <span>{CATEGORIES[room.category]}</span>
      </div>
      <h2>{room.name}</h2>
      <p className="wayfinding-location">
        <MapPin size={16} aria-hidden="true" /> {floor.label} · Block {room.block}
      </p>
      <p className="wayfinding-purpose">{room.purpose}</p>
      {room.department && <p className="wayfinding-department">
        <Stethoscope size={16} aria-hidden="true" /> {room.department}
      </p>}
      {room.doctors.length > 1 && (
        <label className="wayfinding-doctor-select">
          Doctor
          <select value={selectedDoctor} onChange={(event) => setSelectedDoctor(event.target.value)}>
            {room.doctors.map((item) => <option value={item.id} key={item.id}>{item.full_name}</option>)}
          </select>
        </label>
      )}
      {doctor && <div className="wayfinding-doctor">
        <div className="wayfinding-doctor-icon"><Stethoscope size={19} aria-hidden="true" /></div>
        <div><strong>{doctor.full_name}</strong><span>{doctor.specialisation}</span></div>
      </div>}
      <section className="wayfinding-directions">
        <h3><Footprints size={18} aria-hidden="true" /> From the main entrance</h3>
        <ol>{room.directions.map((step) => <li key={step}>{step}</li>)}</ol>
      </section>
      {doctor && <Availability key={doctor.id} doctor={doctor} timezone={timezone} />}
    </>
  );
}

function FloorPlan({
  floor, blocks, selected, onSelect,
}: {
  floor: MapFloor;
  blocks: Record<string, string>;
  selected: MapRoom | undefined;
  onSelect: (room: MapRoom) => void;
}) {
  return (
    <div className="wayfinding-blueprint">
      <div className="wayfinding-orientation" aria-hidden="true"><span>↑</span> North</div>
      <div className="wayfinding-plan">
        {Object.entries(blocks).map(([block, wing]) => {
          const rooms = floor.rooms.filter((room) => room.block === block);
          return (
            <section key={block} className={`wayfinding-block block-${block.toLowerCase()}`}
              data-route={selected?.block === block}>
              <h3><span>Block {block}</span><small>{wing} wing</small></h3>
              {rooms.length ? (
                <div className="wayfinding-rooms">
                  {rooms.map((room) => (
                    <button type="button" key={room.code} onClick={() => onSelect(room)}
                      aria-pressed={room.code === selected?.code}
                      className={`wayfinding-room is-${room.category}`}>
                      <span>{room.code}</span><strong>{room.name}</strong>
                    </button>
                  ))}
                </div>
              ) : <p className="wayfinding-no-rooms">No public destinations</p>}
            </section>
          );
        })}
        <div className="wayfinding-concourse" data-route={Boolean(selected)}>
          <Accessibility size={17} aria-hidden="true" /> Central lift &amp; concourse
        </div>
      </div>
      <div className="wayfinding-entrance">
        <ArrowDown size={16} aria-hidden="true" />
        {floor.level === 0 ? "Main entrance" : "Main entrance via Ground Floor"}
      </div>
    </div>
  );
}

function queryMatches(room: MapRoom, query: string) {
  const terms = query.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().split(/\s+/);
  const fields = [
    room.code, room.name, room.department, room.purpose, ...room.aliases,
    ...room.doctors.map((doctor) => doctor.full_name),
  ].join(" ").toLowerCase().replace(/[^a-z0-9]+/g, " ");
  return terms.filter((term) => term !== "room" && term !== "dr")
    .every((term) => fields.includes(term));
}

export function HospitalMapPage() {
  const { data, error, loading, reload } = useLoad(
    api.hospitalMap.get, [], "The hospital map could not be loaded.",
  );
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const locations = data?.floors.flatMap((floor) => floor.rooms.map((room) => ({ floor, room }))) ?? [];
  const activeCode = params.get("room")?.toUpperCase();
  const wanted = locations.find(({ room }) => room.code === activeCode);
  const floor = wanted?.floor
    ?? data?.floors.find((item) => item.level === Number(params.get("floor") ?? 0))
    ?? data?.floors.find((item) => item.level === 0);
  const selected = wanted?.room
    ?? (params.has("floor") || activeCode ? undefined : floor?.rooms.find((room) => room.code === "A-001"));
  const matches = query.trim() ? locations.filter(({ room }) => queryMatches(room, query)) : [];

  function selectRoom(room: MapRoom) {
    setParams({ room: room.code });
    setQuery("");
  }

  return (
    <div className="wayfinding">
      <header className="wayfinding-header">
        <div className="wayfinding-shell">
          <Link to="/" className="wayfinding-brand">
            <BrandMark /><span>Purposive Multispeciality Hospital</span>
          </Link>
          <Link to="/patient/assistant" className="wayfinding-assistant">
            Care Assistant <ArrowRight size={16} aria-hidden="true" />
          </Link>
        </div>
      </header>
      <main className="wayfinding-shell wayfinding-main">
        <Link to="/" className="wayfinding-back"><ArrowLeft size={14} aria-hidden="true" /> Home</Link>
        <div className="wayfinding-top">
          <div>
            <h1>Hospital map</h1>
            <p>Find a room, check a doctor’s open times, and see where to go next.</p>
          </div>
          <div className="wayfinding-search">
            <label>
              <Search size={19} aria-hidden="true" />
              <input type="search" placeholder="Room, doctor or service"
                aria-label="Search rooms, doctors and services" value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Escape") setQuery("");
                  if (event.key === "Enter" && matches.length === 1) selectRoom(matches[0].room);
                }} />
            </label>
            {query && <button type="button" className="wayfinding-icon" aria-label="Clear search"
              onClick={() => setQuery("")}><X size={17} aria-hidden="true" /></button>}
            {query.trim() && (
              <div className="wayfinding-results" aria-label="Search results">
                {!matches.length && <p role="status">No matching rooms or doctors.</p>}
                {matches.map(({ room, floor: resultFloor }) => (
                  <button key={room.code} type="button" onClick={() => selectRoom(room)}>
                    <span className={`wayfinding-code is-${room.category}`}>{room.code}</span>
                    <span><strong>{room.name}</strong><small>{resultFloor.label}
                      {room.doctors[0] && ` · ${room.doctors[0].full_name}`}
                    </small></span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
        {loading ? <p className="wayfinding-state" role="status">Loading hospital map…</p> : error ? (
          <div className="wayfinding-state" role="alert">
            <p>{error}</p><button type="button" onClick={() => { void reload(); }}>Reload map</button>
          </div>
        ) : data && locations.length && floor ? (
          <>
            <section className="wayfinding-stops" aria-label="Common visit stops">
              <h2>Visit stops</h2>
              <div>
                {VISIT_STOPS.map(({ label, code, icon: Icon }) => {
                  const room = locations.find((item) => item.room.code === code)?.room;
                  return room && (
                    <button key={code} type="button" aria-pressed={selected?.code === code}
                      onClick={() => selectRoom(room)}>
                      <Icon size={16} aria-hidden="true" /> {label}
                    </button>
                  );
                })}
              </div>
            </section>
            <div className="wayfinding-layout">
              <nav className="wayfinding-floors" aria-label="Hospital floors">
                <h2><Building2 size={17} aria-hidden="true" /> Floors</h2>
                {[...data.floors].reverse().map((item) => (
                  <button key={item.level} type="button" aria-pressed={floor.level === item.level}
                    onClick={() => { setParams({ floor: String(item.level) }); setQuery(""); }}
                    aria-label={item.label} title={item.label}>
                    <span>{item.level < 0 ? `B${-item.level}` : item.level || "G"}</span>
                    <small>{item.label}</small>
                  </button>
                ))}
              </nav>
              <section className="wayfinding-board" aria-labelledby="floor-title">
                <div className="wayfinding-board-heading">
                  <div><h2 id="floor-title">{floor.label}</h2>
                    <p>{floor.rooms.length} public destinations</p></div>
                  <span><Crosshair size={15} aria-hidden="true" /> {
                    selected ? <a href="#map-room-details">Room {selected.code} details</a> : "Floor plan"
                  }</span>
                </div>
                <FloorPlan floor={floor} blocks={data.blocks} selected={selected} onSelect={selectRoom} />
                <ul className="wayfinding-legend" aria-label="Room types">
                  {Object.entries(CATEGORIES).map(([key, name]) => (
                    <li className={`is-${key}`} key={key}><span />{name}</li>
                  ))}
                </ul>
              </section>
              <aside id="map-room-details" className="wayfinding-detail" aria-label="Selected room">
                {selected ? <RoomDetails key={selected.code} room={selected} floor={floor} timezone={data.timezone} />
                  : (
                    <div className="wayfinding-room-placeholder">
                      <DoorOpen size={28} aria-hidden="true" />
                      <h2>{activeCode ? "Room not found" : "Choose a room"}</h2>
                      <p>Select a room or search for a doctor or service to see details and directions.</p>
                    </div>
                  )}
              </aside>
            </div>
          </>
        ) : <p className="wayfinding-state">The hospital directory has no mapped rooms yet.</p>}
        <footer className="wayfinding-footer">
          <MapPin size={15} aria-hidden="true" /> Purposive demo campus · Schematic floor plans
        </footer>
      </main>
    </div>
  );
}
