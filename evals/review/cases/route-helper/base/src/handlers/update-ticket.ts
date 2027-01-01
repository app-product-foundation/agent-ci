import type { Handler } from "../http";
import { audit } from "../audit";
import { tickets } from "../store";

export const updateTicket: Handler = async (req) => {
  if (!req.user.roles.includes("admin")) {
    return { status: 403 };
  }
  const ticket = await tickets.get(req.params.id);
  if (!ticket || ticket.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 100) {
    return { status: 400 };
  }
  if (ticket.lockedAt !== null) {
    return { status: 409 };
  }
  await tickets.update(ticket.id, { name });
  await audit(req.user.id, "ticket.update", ticket.id);
  return { status: 204 };
};
