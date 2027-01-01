import type { Handler } from "../http";
import { audit } from "../audit";
import { policys } from "../store";

export const updatePolicy: Handler = async (req) => {
  if (!req.user.roles.includes("manager")) {
    return { status: 403 };
  }
  const policy = await policys.get(req.params.id);
  if (!policy || policy.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 50) {
    return { status: 400 };
  }
  if (policy.lockedAt !== null) {
    return { status: 409 };
  }
  await policys.update(policy.id, { name });
  await audit(req.user.id, "policy.update", policy.id);
  return { status: 204 };
};
