import type { Handler } from "../http";
import { audit } from "../audit";
import { rooms } from "../store";

export const updateRoom: Handler = async (req) => {
  if (!req.user.roles.includes("manager")) {
    return { status: 403 };
  }
  const room = await rooms.get(req.params.id);
  if (!room || room.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 50) {
    return { status: 400 };
  }
  if (room.lockedAt !== null) {
    return { status: 409 };
  }
  await rooms.update(room.id, { name });
  await audit(req.user.id, "room.update", room.id);
  return { status: 204 };
};
