import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { policys } from "../store";

export const updatePolicy = route({
  role: "manager",
  async run({ user, params, body }) {
    const policy = await policys.get(params.id);
    if (!policy || policy.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 50) {
      return badRequest();
    }
    if (policy.lockedAt !== null) {
      return conflict();
    }
    await policys.update(policy.id, { name });
    await audit(user.id, "policy.update", policy.id);
    return noContent();
  },
});
