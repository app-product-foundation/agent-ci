import type { Handler } from "../http";
import { audit } from "../audit";
import { shifts } from "../store";

export const updateShift: Handler = async (req) => {
  if (!req.user.roles.includes("member")) {
    return { status: 403 };
  }
  const shift = await shifts.get(req.params.id);
  if (!shift || shift.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 20) {
    return { status: 400 };
  }
  if (shift.lockedAt !== null) {
    return { status: 409 };
  }
  await shifts.update(shift.id, { name });
  await audit(req.user.id, "shift.update", shift.id);
  return { status: 204 };
};
