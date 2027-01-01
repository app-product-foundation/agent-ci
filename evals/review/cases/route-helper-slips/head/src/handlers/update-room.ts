import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { rooms } from "../store";

export const updateRoom = route({
  role: "manager",
  async run({ user, params, body }) {
    const room = await rooms.get(params.id);
    if (!room || room.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 50) {
      return badRequest();
    }
    if (room.lockedAt !== null) {
      return conflict();
    }
    await rooms.update(room.id, { name });
    await audit(user.id, "room.update", room.id);
    return noContent();
  },
});
