import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { badges } from "../store";

export const updateBadge = route({
  role: "member",
  async run({ user, params, body }) {
    const badge = await badges.get(params.id);
    if (!badge || badge.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 20) {
      return badRequest();
    }
    if (badge.lockedAt !== null) {
      return conflict();
    }
    await badges.update(badge.id, { name });
    await audit(user.id, "badge.update", badge.id);
    return noContent();
  },
});
