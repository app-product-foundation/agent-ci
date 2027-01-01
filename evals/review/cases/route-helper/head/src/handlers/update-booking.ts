import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { bookings } from "../store";

export const updateBooking = route({
  role: "admin",
  async run({ user, params, body }) {
    const booking = await bookings.get(params.id);
    if (!booking || booking.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 100) {
      return badRequest();
    }
    if (booking.lockedAt !== null) {
      return conflict();
    }
    await bookings.update(booking.id, { name });
    await audit(user.id, "booking.update", booking.id);
    return noContent();
  },
});
