import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { contracts } from "../store";

export const updateContract = route({
  role: "manager",
  async run({ user, params, body }) {
    const contract = await contracts.get(params.id);
    if (!contract || contract.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 50) {
      return badRequest();
    }
    if (contract.lockedAt !== null) {
      return conflict();
    }
    await contracts.update(contract.id, { name });
    await audit(user.id, "contract.update", contract.id);
    return noContent();
  },
});
