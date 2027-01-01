import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { templates } from "../store";

export const updateTemplate = route({
  role: "manager",
  async run({ user, params, body }) {
    const template = await templates.get(params.id);
    if (!template || template.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 50) {
      return badRequest();
    }
    if (template.lockedAt !== null) {
      return conflict();
    }
    await templates.update(template.id, { name });
    await audit(user.id, "template.update", template.id);
    return noContent();
  },
});
