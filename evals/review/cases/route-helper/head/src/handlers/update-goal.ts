import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { goals } from "../store";

export const updateGoal = route({
  role: "member",
  async run({ user, params, body }) {
    const goal = await goals.get(params.id);
    if (!goal || goal.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 20) {
      return badRequest();
    }
    if (goal.lockedAt !== null) {
      return conflict();
    }
    await goals.update(goal.id, { name });
    await audit(user.id, "goal.update", goal.id);
    return noContent();
  },
});
