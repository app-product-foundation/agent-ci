import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { webhooks } from "../store";

export const updateWebhook = route({
  role: "manager",
  async run({ user, params, body }) {
    const webhook = await webhooks.get(params.id);
    if (!webhook || webhook.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 50) {
      return badRequest();
    }
    if (webhook.lockedAt !== null) {
      return conflict();
    }
    await webhooks.update(webhook.id, { name });
    await audit(user.id, "webhook.update", webhook.id);
    return noContent();
  },
});
