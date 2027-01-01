import type { Handler } from "../http";
import { audit } from "../audit";
import { contracts } from "../store";

export const updateContract: Handler = async (req) => {
  if (!req.user.roles.includes("manager")) {
    return { status: 403 };
  }
  const contract = await contracts.get(req.params.id);
  if (!contract || contract.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 50) {
    return { status: 400 };
  }
  if (contract.lockedAt !== null) {
    return { status: 409 };
  }
  await contracts.update(contract.id, { name });
  await audit(req.user.id, "contract.update", contract.id);
  return { status: 204 };
};
