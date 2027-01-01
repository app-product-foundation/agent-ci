import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { budgets } from "../store";

export const updateBudget = route({
  role: "admin",
  async run({ user, params, body }) {
    const budget = await budgets.get(params.id);
    if (!budget || budget.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 100) {
      return badRequest();
    }
    if (budget.lockedAt !== null) {
      return conflict();
    }
    await budgets.update(budget.id, { name });
    await audit(user.id, "budget.update", budget.id);
    return noContent();
  },
});
