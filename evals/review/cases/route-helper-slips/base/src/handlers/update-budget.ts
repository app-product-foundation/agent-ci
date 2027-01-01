import type { Handler } from "../http";
import { audit } from "../audit";
import { budgets } from "../store";

export const updateBudget: Handler = async (req) => {
  if (!req.user.roles.includes("admin")) {
    return { status: 403 };
  }
  const budget = await budgets.get(req.params.id);
  if (!budget || budget.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 100) {
    return { status: 400 };
  }
  if (budget.lockedAt !== null) {
    return { status: 409 };
  }
  await budgets.update(budget.id, { name });
  await audit(req.user.id, "budget.update", budget.id);
  return { status: 204 };
};
