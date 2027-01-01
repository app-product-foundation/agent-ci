import type { Handler } from "../http";
import { audit } from "../audit";
import { webhooks } from "../store";

export const updateWebhook: Handler = async (req) => {
  if (!req.user.roles.includes("manager")) {
    return { status: 403 };
  }
  const webhook = await webhooks.get(req.params.id);
  if (!webhook || webhook.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 50) {
    return { status: 400 };
  }
  if (webhook.lockedAt !== null) {
    return { status: 409 };
  }
  await webhooks.update(webhook.id, { name });
  await audit(req.user.id, "webhook.update", webhook.id);
  return { status: 204 };
};
