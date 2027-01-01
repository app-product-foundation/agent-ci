import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { shifts } from "../store";

export const updateShift = route({
  role: "member",
  async run({ user, params, body }) {
    const shift = await shifts.get(params.id);
    if (!shift || shift.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 20) {
      return badRequest();
    }
    if (shift.lockedAt !== null) {
      return conflict();
    }
    await shifts.update(shift.id, { name });
    await audit(user.id, "shift.update", shift.id);
    return noContent();
  },
});
