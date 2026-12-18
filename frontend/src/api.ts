const API = "";

async function request(path: string, options: RequestInit = {}) {
  const token = localStorage.getItem("qazaqtrip_token");
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(body.detail || "Request failed");
  }
  return response.json();
}

export const api = {
  register: (body: unknown) => request("/api/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: unknown) => request("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
  me: () => request("/api/auth/me"),
  destinations: () => request("/api/destinations"),
  tours: (query = "") => request(`/api/tours${query}`),
  tour: (id: number) => request(`/api/tours/${id}`),
  bookings: () => request("/api/bookings"),
  createBooking: (body: unknown) => request("/api/bookings", { method: "POST", body: JSON.stringify(body) }),
  cancelBooking: (id: number) => request(`/api/bookings/${id}/cancel`, { method: "POST" }),
  payment: (body: unknown) => request("/api/payments", { method: "POST", body: JSON.stringify(body) }),
  notifications: () => request("/api/notifications"),
  readNotification: (id: number) => request(`/api/notifications/${id}/read`, { method: "PATCH" }),
};
