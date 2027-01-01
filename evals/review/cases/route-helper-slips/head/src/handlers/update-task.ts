import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { tasks } from "../store";

export const updateTask = route({
  role: "manager",
  async run({ user, params, body }) {
    const task = await tasks.get(params.id);
    if (!task || task.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 50) {
      return badRequest();
    }
    if (task.lockedAt !== null) {
      return conflict();
    }
    await tasks.update(task.id, { name });
    await audit(user.id, "task.update", task.id);
    return noContent();
  },
});
