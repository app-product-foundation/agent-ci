import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { tickets } from "../store";

export const updateTicket = route({
  role: "admin",
  async run({ user, params, body }) {
    const ticket = await tickets.get(params.id);
    if (!ticket || ticket.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 100) {
      return badRequest();
    }
    if (ticket.lockedAt !== null) {
      return conflict();
    }
    await tickets.update(ticket.id, { name });
    await audit(user.id, "ticket.update", ticket.id);
    return noContent();
  },
});
