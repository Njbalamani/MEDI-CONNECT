const bookingRoot = document.getElementById("booking-root");

if (bookingRoot) {
  const { useCallback, useEffect, useMemo, useState } = React;
  const doctorId = bookingRoot.getAttribute("data-doctor-id") || "0";
  const defaultDate = bookingRoot.getAttribute("data-default-date") || "";

  function cookieToken() {
    const parts = document.cookie ? document.cookie.split(";") : [];
    for (const part of parts) {
      const trimmed = part.trim();
      if (trimmed.startsWith("csrftoken=")) {
        return decodeURIComponent(trimmed.substring("csrftoken=".length));
      }
    }
    return "";
  }

  function token() {
    if (window.NexaFlow && typeof window.NexaFlow.csrfToken === "function") {
      return window.NexaFlow.csrfToken() || cookieToken();
    }
    return cookieToken();
  }

  function normalizeSlots(payload) {
    if (Array.isArray(payload)) {
      return payload;
    }
    if (Array.isArray(payload && payload.results)) {
      return payload.results;
    }
    if (Array.isArray(payload && payload.slots)) {
      return payload.slots;
    }
    if (Array.isArray(payload && payload.available_slots)) {
      return payload.available_slots;
    }
    return [];
  }

  function BookingApp() {
    const [date, setDate] = useState(defaultDate);
    const [slots, setSlots] = useState([]);
    const [selectedSlot, setSelectedSlot] = useState(null);
    const [reason, setReason] = useState("");
    const [loading, setLoading] = useState(false);
    const [submitting, setSubmitting] = useState(false);
    const [message, setMessage] = useState({ type: "", text: "" });

    const loadSlots = useCallback(function () {
      if (!doctorId || doctorId === "0") {
        setSlots([]);
        setMessage({ type: "error", text: "Select a doctor to see available appointment times." });
        return Promise.resolve();
      }
      const params = new URLSearchParams();
      if (date) {
        params.set("date_from", date);
        params.set("date_to", date);
      }
      const query = params.toString();
      const endpoint = `/api/doctors/${doctorId}/available-slots/` + (query ? "?" + query : "");
      setLoading(true);
      setMessage({ type: "", text: "" });
      return fetch(endpoint, {
        method: "GET",
        credentials: "same-origin",
        headers: { Accept: "application/json" }
      })
        .then(function (response) {
          if (!response.ok) {
            throw new Error("Availability could not be loaded.");
          }
          return response.json();
        })
        .then(function (payload) {
          const available = normalizeSlots(payload);
          setSlots(available);
          setSelectedSlot(null);
          if (!available.length) {
            setMessage({ type: "error", text: "No open slots match this filter." });
          }
        })
        .catch(function (error) {
          setSlots([]);
          setMessage({ type: "error", text: error.message });
        })
        .finally(function () {
          setLoading(false);
        });
    }, [date]);

    useEffect(function () {
      loadSlots();
    }, [loadSlots]);

    const groupedSlots = useMemo(function () {
      const groups = {};
      slots.forEach(function (slot) {
        const key = slot.date || "Date to be confirmed";
        if (!groups[key]) {
          groups[key] = [];
        }
        groups[key].push(slot);
      });
      return Object.keys(groups)
        .sort()
        .map(function (key) {
          return { date: key, slots: groups[key] };
        });
    }, [slots]);

    function submitBooking(event) {
      event.preventDefault();
      if (!selectedSlot) {
        setMessage({ type: "error", text: "Choose an available time first." });
        return;
      }
      setSubmitting(true);
      setMessage({ type: "", text: "" });
      fetch("/api/appointments/", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          "X-CSRFToken": token()
        },
        body: JSON.stringify({
          doctor: Number(doctorId),
          slot: Number(selectedSlot.id || selectedSlot.pk),
          reason: reason.trim()
        })
      })
        .then(function (response) {
          return response.json().catch(function () {
            return {};
          }).then(function (payload) {
            if (!response.ok) {
              const detail = payload.detail || payload.error || payload.reason || "Booking could not be completed.";
              throw new Error(Array.isArray(detail) ? detail.join(" ") : String(detail));
            }
            setMessage({ type: "success", text: "Appointment booked successfully." });
            setReason("");
            setSelectedSlot(null);
            return loadSlots();
          });
        })
        .catch(function (error) {
          setMessage({ type: "error", text: error.message });
        })
        .finally(function () {
          setSubmitting(false);
        });
    }

    return (
      <div className="booking-shell">
        <section className="glass-card booking-card">
          <div className="booking-filter">
            <div className="form-field">
              <label htmlFor="booking-date">Appointment date</label>
              <input
                id="booking-date"
                className="form-control"
                type="date"
                value={date}
                onChange={function (event) {
                  setDate(event.target.value);
                }}
              />
            </div>
            <button className="button button-secondary" type="button" onClick={function () { setDate(""); }}>
              Show all dates
            </button>
          </div>
          {message.text ? (
            <p className={"booking-status booking-status-" + (message.type || "info")} role="status">
              {message.text}
            </p>
          ) : null}
        </section>

        <section className="glass-card booking-card">
          <div className="panel-head">
            <div>
              <p className="eyebrow">Live availability</p>
              <h2>Select a time</h2>
            </div>
            {loading ? <span className="muted">Loading...</span> : null}
          </div>
          {groupedSlots.length ? (
            groupedSlots.map(function (group) {
              return (
                <div className="booking-day" key={group.date}>
                  <h3>{group.date}</h3>
                  <div className="slot-grid">
                    {group.slots.map(function (slot, index) {
                      const slotKey = String(slot.id || slot.pk || index);
                      const isSelected = selectedSlot && String(selectedSlot.id || selectedSlot.pk) === slotKey;
                      const available = slot.is_available !== false;
                      return (
                        <button
                          type="button"
                          key={slotKey}
                          className={"slot-button" + (isSelected ? " selected" : "")}
                          disabled={!available}
                          aria-pressed={isSelected ? "true" : "false"}
                          onClick={function () { setSelectedSlot(slot); }}
                        >
                          <strong>{slot.start_time || "Time"}</strong>
                          <span>{slot.end_time ? " - " + slot.end_time : ""}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })
          ) : !loading ? (
            <p className="empty-state">Choose a date to load open consultation times.</p>
          ) : null}
        </section>

        <section className="glass-card booking-card">
          <form onSubmit={submitBooking}>
            <div className="form-field">
              <label htmlFor="booking-reason">Reason for visit</label>
              <textarea
                id="booking-reason"
                className="form-control"
                rows="4"
                value={reason}
                onChange={function (event) { setReason(event.target.value); }}
                placeholder="Briefly describe what you would like to discuss"
                required
              />
            </div>
            <button className="button button-primary" type="submit" disabled={submitting || !selectedSlot}>
              {submitting ? "Booking..." : "Confirm appointment"}
            </button>
          </form>
        </section>
      </div>
    );
  }

  if (window.ReactDOM && typeof window.ReactDOM.createRoot === "function") {
    window.ReactDOM.createRoot(bookingRoot).render(<BookingApp />);
  } else if (window.ReactDOM) {
    window.ReactDOM.render(<BookingApp />, bookingRoot);
  }
}
