import type { Handler } from "../http";
import { audit } from "../audit";
import { badges } from "../store";

export const updateBadge: Handler = async (req) => {
  if (!req.user.roles.includes("member")) {
    return { status: 403 };
  }
  const badge = await badges.get(req.params.id);
  if (!badge || badge.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 20) {
    return { status: 400 };
  }
  if (badge.lockedAt !== null) {
    return { status: 409 };
  }
  await badges.update(badge.id, { name });
  await audit(req.user.id, "badge.update", badge.id);
  return { status: 204 };
};
