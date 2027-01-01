import type { Handler } from "../http";
import { audit } from "../audit";
import { goals } from "../store";

export const updateGoal: Handler = async (req) => {
  if (!req.user.roles.includes("member")) {
    return { status: 403 };
  }
  const goal = await goals.get(req.params.id);
  if (!goal || goal.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 20) {
    return { status: 400 };
  }
  if (goal.lockedAt !== null) {
    return { status: 409 };
  }
  await goals.update(goal.id, { name });
  await audit(req.user.id, "goal.update", goal.id);
  return { status: 204 };
};
