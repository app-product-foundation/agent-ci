import type { Handler } from "../http";
import { audit } from "../audit";
import { templates } from "../store";

export const updateTemplate: Handler = async (req) => {
  if (!req.user.roles.includes("manager")) {
    return { status: 403 };
  }
  const template = await templates.get(req.params.id);
  if (!template || template.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 50) {
    return { status: 400 };
  }
  if (template.lockedAt !== null) {
    return { status: 409 };
  }
  await templates.update(template.id, { name });
  await audit(req.user.id, "template.update", template.id);
  return { status: 204 };
};
