import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { projects } from "../store";

export const updateProject = route({
  role: "member",
  async run({ user, params, body }) {
    const project = await projects.get(params.id);
    if (!project || project.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 20) {
      return badRequest();
    }
    if (project.lockedAt !== null) {
      return conflict();
    }
    await projects.update(project.id, { name });
    await audit(user.id, "project.update", project.id);
    return noContent();
  },
});
