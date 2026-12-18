import { useEffect, useState } from "react";
import { CalendarDays, MapPin, Search, Ticket, Bell, User, LogOut } from "lucide-react";
import { api } from "./api";

type Tour = { id: number; title: string; description: string; price: number | string; available_seats: number; start_date: string; end_date: string };
type Booking = { id: number; tour_id: number; seats: number; total_price: number | string; status: string };
type Notification = { id: number; event_type: string; message: string; is_read: boolean };

export default function App() {
  const [token, setToken] = useState(localStorage.getItem("qazaqtrip_token"));
  const [view, setView] = useState("tours");
  const [tours, setTours] = useState<Tour[]>([]);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [auth, setAuth] = useState({ full_name: "", email: "", password: "" });
  const [authMode, setAuthMode] = useState<"login" | "register">("login");

  async function loadTours(search = "") {
    setLoading(true); setError("");
    try { setTours(await api.tours(search ? `?q=${encodeURIComponent(search)}&size=50` : "?size=50")); }
    catch (e) { setError((e as Error).message); }
    finally { setLoading(false); }
  }

  async function loadBookings() {
    try { setBookings(await api.bookings()); } catch (e) { setError((e as Error).message); }
  }

  async function loadNotifications() {
    try { setNotifications(await api.notifications()); } catch (e) { setError((e as Error).message); }
  }

  useEffect(() => { loadTours(); }, []);
  useEffect(() => {
    if (token) {
      if (view === "bookings") loadBookings();
      if (view === "notifications") loadNotifications();
    }
  }, [token, view]);

  async function authenticate(e: React.FormEvent) {
    e.preventDefault(); setError("");
    try {
      if (authMode === "register") await api.register(auth);
      const result = await api.login({ email: auth.email, password: auth.password });
      localStorage.setItem("qazaqtrip_token", result.access_token);
      setToken(result.access_token); setView("tours");
    } catch (e) { setError((e as Error).message); }
  }

  async function book(tour: Tour) {
    if (!token) { setView("account"); return; }
    try {
      await api.createBooking({ tour_id: tour.id, seats: 1, idempotency_key: `booking-${crypto.randomUUID()}` });
      await loadTours(query);
      setView("bookings");
    } catch (e) { setError((e as Error).message); }
  }

  async function pay(bookingId: number) {
    try {
      await api.payment({ booking_id: bookingId, idempotency_key: `payment-${crypto.randomUUID()}`, simulate_success: true });
      await loadBookings();
    } catch (e) { setError((e as Error).message); }
  }

  async function cancel(id: number) {
    try { await api.cancelBooking(id); await loadBookings(); } catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="app">
      <header>
        <button className="brand" onClick={() => setView("tours")}><span>Q</span> QazaqTrip</button>
        <nav>
          <button className={view === "tours" ? "active" : ""} onClick={() => setView("tours")}><Search size={17}/> Tours</button>
          {token && <button className={view === "bookings" ? "active" : ""} onClick={() => setView("bookings")}><Ticket size={17}/> My bookings</button>}
          {token && <button className={view === "notifications" ? "active" : ""} onClick={() => setView("notifications")}><Bell size={17}/> Notifications</button>}
          <button className={view === "account" ? "active" : ""} onClick={() => setView("account")}>{token ? <><User size={17}/> Account</> : "Sign in"}</button>
        </nav>
      </header>

      {error && <div className="alert" role="alert">{error}<button onClick={() => setError("")}>×</button></div>}

      {view === "tours" && (
        <>
          <section className="hero">
            <div><p className="eyebrow">DISCOVER KAZAKHSTAN</p><h1>Find your next<br/><em>great journey</em></h1></div>
            <div className="search"><Search size={20}/><input value={query} onChange={e => setQuery(e.target.value)} onKeyDown={e => e.key === "Enter" && loadTours(query)} placeholder="Search destinations and tours"/><button onClick={() => loadTours(query)}>Explore</button></div>
          </section>
          <main>
            <div className="section-title"><div><p>CURATED EXPERIENCES</p><h2>Popular tours</h2></div><span>{tours.length} journeys</span></div>
            {loading ? <div className="empty">Loading tours…</div> : tours.length === 0 ? <div className="empty">No tours match this search.</div> :
              <div className="tour-grid">{tours.map((tour, index) => (
                <article className="tour-card" key={tour.id}>
                  <div className={`tour-image image-${index % 5}`}><span>{tour.available_seats} seats left</span></div>
                  <div className="tour-body">
                    <p className="location"><MapPin size={14}/> Kazakhstan</p>
                    <h3>{tour.title}</h3>
                    <p>{tour.description}</p>
                    <div className="dates"><CalendarDays size={15}/>{tour.start_date} — {tour.end_date}</div>
                    <div className="card-footer"><div><small>FROM</small><strong>{Number(tour.price).toLocaleString()} ₸</strong></div><button onClick={() => book(tour)}>Book now</button></div>
                  </div>
                </article>
              ))}</div>}
          </main>
        </>
      )}

      {view === "account" && (
        <main className="auth-wrap">
          {token ? <div className="panel"><h2>Account</h2><p>You are signed in.</p><button className="primary" onClick={() => { localStorage.removeItem("qazaqtrip_token"); setToken(null); setView("tours"); }}><LogOut size={17}/> Sign out</button></div> :
            <form className="panel" onSubmit={authenticate}>
              <h2>{authMode === "login" ? "Welcome back" : "Create account"}</h2>
              {authMode === "register" && <label>Full name<input required value={auth.full_name} onChange={e => setAuth({...auth, full_name: e.target.value})}/></label>}
              <label>Email<input type="email" required value={auth.email} onChange={e => setAuth({...auth, email: e.target.value})}/></label>
              <label>Password<input type="password" required minLength={8} value={auth.password} onChange={e => setAuth({...auth, password: e.target.value})}/></label>
              <button className="primary" type="submit">{authMode === "login" ? "Sign in" : "Register"}</button>
              <button type="button" className="link" onClick={() => setAuthMode(authMode === "login" ? "register" : "login")}>{authMode === "login" ? "Create an account" : "Already registered? Sign in"}</button>
            </form>}
        </main>
      )}

      {view === "bookings" && <main><div className="section-title"><div><p>YOUR JOURNEY</p><h2>Booking history</h2></div></div>{bookings.length === 0 ? <div className="empty">No bookings yet.</div> : <div className="booking-list">{bookings.map(b => <article className="booking" key={b.id}><div><small>BOOKING #{b.id}</small><h3>{Number(b.total_price).toLocaleString()} ₸ · {b.seats} seat(s)</h3></div><span className={`status ${b.status.toLowerCase()}`}>{b.status}</span><div className="actions">{b.status === "PENDING" && <><button onClick={() => pay(b.id)}>Pay</button><button className="danger" onClick={() => cancel(b.id)}>Cancel</button></>}</div></article>)}</div>}</main>}

      {view === "notifications" && <main><div className="section-title"><div><p>UPDATES</p><h2>Notifications</h2></div></div>{notifications.length === 0 ? <div className="empty">No notifications yet.</div> : <div className="notification-list">{notifications.map(n => <article className={n.is_read ? "notification" : "notification unread"} key={n.id}><div><strong>{n.event_type}</strong><p>{n.message}</p></div>{!n.is_read && <button onClick={async () => { await api.readNotification(n.id); loadNotifications(); }}>Mark read</button>}</article>)}</div>}</main>}
    </div>
  );
}
