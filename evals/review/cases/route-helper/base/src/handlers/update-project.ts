import type { Handler } from "../http";
import { audit } from "../audit";
import { projects } from "../store";

export const updateProject: Handler = async (req) => {
  if (!req.user.roles.includes("member")) {
    return { status: 403 };
  }
  const project = await projects.get(req.params.id);
  if (!project || project.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 20) {
    return { status: 400 };
  }
  if (project.lockedAt !== null) {
    return { status: 409 };
  }
  await projects.update(project.id, { name });
  await audit(req.user.id, "project.update", project.id);
  return { status: 204 };
};
