const vehicleTable = document.getElementById("vehicle-table");
const vehicleSearch = document.getElementById("vehicle-search");
const vehicleDialog = document.getElementById("vehicle-dialog");
const locationDialog = document.getElementById("location-dialog");
const historyDialog = document.getElementById("history-dialog");
const vehicleForm = document.getElementById("vehicle-form");
const locationForm = document.getElementById("location-form");

let vehicles = [];
let selectedVehicleId = null;
let toastTimer;

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (body.error) message = body.error;
    } catch {
      // Keep the HTTP status message when the server does not return JSON.
    }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function vehicleStatus(vehicle) {
  if (!vehicle.recorded_at || !isRecent(vehicle.recorded_at)) return "offline";
  if (Number(vehicle.speed) > 1) return "moving";
  return "parked";
}

function isRecent(timestamp) {
  if (!timestamp) return false;
  const elapsed = Date.now() - new Date(timestamp).getTime();
  return Number.isFinite(elapsed) && elapsed >= -60000 && elapsed <= 15 * 60 * 1000;
}

function formatTime(timestamp) {
  if (!timestamp) return "No update";
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return "Unknown time";
  const elapsed = Math.max(0, Date.now() - date.getTime());
  if (elapsed < 60_000) return "Just now";
  if (elapsed < 60 * 60_000) return `${Math.floor(elapsed / 60_000)} min ago`;
  if (elapsed < 24 * 60 * 60_000) return `${Math.floor(elapsed / (60 * 60_000))} hr ago`;
  return date.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function vehicleIcon() {
  return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 16v-3.5l2-5h13l2 5V16M3.5 13h17M6 16v3m12-3v3M7 10h10"/><circle cx="7" cy="16" r="1"/><circle cx="17" cy="16" r="1"/></svg>';
}

function pinIcon() {
  return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2.3"/></svg>';
}

function updateStats() {
  const moving = vehicles.filter((vehicle) => vehicleStatus(vehicle) === "moving" && isRecent(vehicle.recorded_at)).length;
  const parked = vehicles.filter((vehicle) => vehicleStatus(vehicle) === "parked").length;
  const offline = vehicles.length - moving - parked;
  document.getElementById("total-count").textContent = vehicles.length;
  document.getElementById("moving-count").textContent = moving;
  document.getElementById("parked-count").textContent = parked;
  document.getElementById("offline-count").textContent = offline;
  document.getElementById("nav-count").textContent = vehicles.length;
}

function renderVehicles() {
  const query = vehicleSearch.value.trim().toLowerCase();
  const filtered = vehicles.filter((vehicle) => (
    `${vehicle.registration} ${vehicle.make} ${vehicle.model} ${vehicle.year}`.toLowerCase().includes(query)
  ));
  document.getElementById("vehicle-summary").textContent = query
    ? `Showing ${filtered.length} of ${vehicles.length} vehicles`
    : `Showing ${vehicles.length} vehicle${vehicles.length === 1 ? "" : "s"}`;
  document.getElementById("clear-search").hidden = !query;

  if (!filtered.length) {
    const message = vehicles.length ? "No vehicles match your search." : "No vehicles registered yet. Add your first vehicle to get started.";
    vehicleTable.innerHTML = `<tr><td class="empty-state" colspan="6">${escapeHtml(message)}</td></tr>`;
    return;
  }

  vehicleTable.innerHTML = filtered.map((vehicle) => {
    const status = vehicleStatus(vehicle);
    const statusLabel = status === "moving" ? "Moving" : status === "parked" ? "Parked" : "No signal";
    const location = vehicle.latitude === null
      ? '<span class="last-location">No location yet</span>'
      : `<span class="location-coords">${Number(vehicle.latitude).toFixed(4)}, ${Number(vehicle.longitude).toFixed(4)}</span><span class="location-time">${escapeHtml(formatTime(vehicle.recorded_at))}</span>`;
    const speed = vehicle.speed === null ? "—" : `${Number(vehicle.speed).toLocaleString(undefined, { maximumFractionDigits: 1 })} <small>km/h</small>`;
    return `<tr>
      <td><div class="vehicle-cell"><span class="vehicle-icon">${vehicleIcon()}</span><div><div class="vehicle-name">${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)}</div><div class="vehicle-subtitle">${escapeHtml(vehicle.year)}</div></div></div></td>
      <td><code class="registration">${escapeHtml(vehicle.registration)}</code></td>
      <td><span class="last-location">${location}</span></td>
      <td><span class="speed">${speed}</span></td>
      <td><span class="status-pill status-${status}">${statusLabel}</span></td>
      <td><div class="row-actions">
        <button class="icon-button" data-action="location" data-id="${vehicle.id}" aria-label="Update location for ${escapeHtml(vehicle.registration)}" title="Update location">${pinIcon()}</button>
        <button class="icon-button" data-action="history" data-id="${vehicle.id}" aria-label="View location history for ${escapeHtml(vehicle.registration)}" title="Location history"><svg viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5m4-1v5l3 2"/></svg></button>
        <button class="icon-button danger" data-action="delete" data-id="${vehicle.id}" aria-label="Remove ${escapeHtml(vehicle.registration)}" title="Remove vehicle"><svg viewBox="0 0 24 24"><path d="M4 7h16M10 11v6m4-6v6M5.5 7l1 13h11l1-13M9 7V4h6v3"/></svg></button>
      </div></td>
    </tr>`;
  }).join("");
}

function renderActivity() {
  const recent = vehicles
    .filter((vehicle) => vehicle.recorded_at)
    .sort((a, b) => new Date(b.recorded_at) - new Date(a.recorded_at))
    .slice(0, 5);
  const list = document.getElementById("activity-list");
  if (!recent.length) {
    list.innerHTML = `<div class="activity-empty"><span class="activity-empty-icon">${pinIcon()}</span><strong>No location updates yet</strong><span>Updates will appear here as your vehicles report in.</span></div>`;
    return;
  }
  list.innerHTML = recent.map((vehicle) => `
    <div class="activity-item">
      <span class="activity-marker">${pinIcon()}</span>
      <div class="activity-copy">
        <div class="activity-title">${escapeHtml(vehicle.registration)} · ${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)}</div>
        <div class="activity-detail">${Number(vehicle.latitude).toFixed(4)}, ${Number(vehicle.longitude).toFixed(4)} · ${Number(vehicle.speed).toLocaleString(undefined, { maximumFractionDigits: 1 })} km/h</div>
        <div class="activity-time">${escapeHtml(formatTime(vehicle.recorded_at))}</div>
      </div>
    </div>`).join("");
}

async function loadVehicles() {
  try {
    vehicles = await request("/api/vehicles");
    updateStats();
    renderVehicles();
    renderActivity();
  } catch (error) {
    vehicleTable.innerHTML = `<tr><td class="empty-state" colspan="6">Could not load vehicles: ${escapeHtml(error.message)}</td></tr>`;
    showToast(error.message, true);
    return false;
  }
  return true;
}

function showToast(message, isError = false) {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("show");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("show"), 2800);
}

function setBusy(button, busy, busyText) {
  if (busy) {
    button.dataset.originalText = button.textContent;
    button.textContent = busyText;
    button.disabled = true;
  } else {
    button.textContent = button.dataset.originalText || button.textContent;
    button.disabled = false;
  }
}

document.getElementById("add-vehicle-button").addEventListener("click", () => {
  document.getElementById("vehicle-form-error").textContent = "";
  vehicleForm.reset();
  vehicleDialog.showModal();
  vehicleForm.elements.registration.focus();
});

document.querySelectorAll("[data-close-dialog]").forEach((button) => {
  button.addEventListener("click", () => button.closest("dialog").close());
});

vehicleForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = document.getElementById("save-vehicle-button");
  const errorElement = document.getElementById("vehicle-form-error");
  errorElement.textContent = "";
  const data = Object.fromEntries(new FormData(vehicleForm));
  setBusy(button, true, "Saving...");
  try {
    await request("/api/vehicles", { method: "POST", body: JSON.stringify(data) });
    vehicleDialog.close();
    await loadVehicles();
    showToast("Vehicle added to your fleet.");
  } catch (error) {
    errorElement.textContent = error.message;
  } finally {
    setBusy(button, false);
  }
});

vehicleTable.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const vehicle = vehicles.find((item) => item.id === Number(button.dataset.id));
  if (!vehicle) return;

  if (button.dataset.action === "location") {
    selectedVehicleId = vehicle.id;
    document.getElementById("location-vehicle-name").textContent = `${vehicle.registration} · ${vehicle.make} ${vehicle.model}`;
    document.getElementById("location-form-error").textContent = "";
    locationForm.reset();
    locationDialog.showModal();
    locationForm.elements.latitude.focus();
    return;
  }

  if (button.dataset.action === "history") {
    await showHistory(vehicle);
    return;
  }

  if (button.dataset.action === "delete") {
    const confirmed = window.confirm(`Remove ${vehicle.registration} and its location history?`);
    if (!confirmed) return;
    button.disabled = true;
    try {
      await request(`/api/vehicles/${vehicle.id}`, { method: "DELETE" });
      await loadVehicles();
      showToast("Vehicle and its location history removed.");
    } catch (error) {
      button.disabled = false;
      showToast(error.message, true);
    }
  }
});

locationForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = document.getElementById("save-location-button");
  const errorElement = document.getElementById("location-form-error");
  errorElement.textContent = "";
  const data = Object.fromEntries(new FormData(locationForm));
  setBusy(button, true, "Saving...");
  try {
    await request(`/api/vehicles/${selectedVehicleId}/locations`, {
      method: "POST",
      body: JSON.stringify(data),
    });
    locationDialog.close();
    await loadVehicles();
    showToast("Vehicle location updated.");
  } catch (error) {
    errorElement.textContent = error.message;
  } finally {
    setBusy(button, false);
  }
});

async function showHistory(vehicle) {
  const list = document.getElementById("history-list");
  document.getElementById("history-title").textContent = `${vehicle.registration} · Location history`;
  list.innerHTML = '<div class="history-empty">Loading location history...</div>';
  historyDialog.showModal();
  try {
    const history = await request(`/api/vehicles/${vehicle.id}/locations`);
    if (!history.length) {
      list.innerHTML = '<div class="history-empty">No location updates have been recorded for this vehicle.</div>';
      return;
    }
    list.innerHTML = history.map((location) => `
      <div class="history-item">
        <div><div class="history-coordinates">${Number(location.latitude).toFixed(6)}, ${Number(location.longitude).toFixed(6)}</div><div class="history-meta">${escapeHtml(new Date(location.recorded_at).toLocaleString())}</div></div>
        <div class="history-speed">${Number(location.speed).toLocaleString(undefined, { maximumFractionDigits: 1 })} km/h</div>
      </div>`).join("");
  } catch (error) {
    list.innerHTML = `<div class="history-empty">${escapeHtml(error.message)}</div>`;
  }
}

vehicleSearch.addEventListener("input", renderVehicles);
document.getElementById("clear-search").addEventListener("click", () => {
  vehicleSearch.value = "";
  renderVehicles();
  vehicleSearch.focus();
});
document.getElementById("refresh-button").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    if (await loadVehicles()) showToast("Fleet locations refreshed.");
  } finally {
    button.disabled = false;
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) {
    event.preventDefault();
    vehicleSearch.focus();
  }
});

loadVehicles();
