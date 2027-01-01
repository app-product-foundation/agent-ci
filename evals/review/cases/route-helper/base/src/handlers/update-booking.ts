import type { Handler } from "../http";
import { audit } from "../audit";
import { bookings } from "../store";

export const updateBooking: Handler = async (req) => {
  if (!req.user.roles.includes("admin")) {
    return { status: 403 };
  }
  const booking = await bookings.get(req.params.id);
  if (!booking || booking.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 100) {
    return { status: 400 };
  }
  if (booking.lockedAt !== null) {
    return { status: 409 };
  }
  await bookings.update(booking.id, { name });
  await audit(req.user.id, "booking.update", booking.id);
  return { status: 204 };
};
