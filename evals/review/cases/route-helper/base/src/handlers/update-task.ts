import type { Handler } from "../http";
import { audit } from "../audit";
import { tasks } from "../store";

export const updateTask: Handler = async (req) => {
  if (!req.user.roles.includes("manager")) {
    return { status: 403 };
  }
  const task = await tasks.get(req.params.id);
  if (!task || task.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 50) {
    return { status: 400 };
  }
  if (task.lockedAt !== null) {
    return { status: 409 };
  }
  await tasks.update(task.id, { name });
  await audit(req.user.id, "task.update", task.id);
  return { status: 204 };
};
