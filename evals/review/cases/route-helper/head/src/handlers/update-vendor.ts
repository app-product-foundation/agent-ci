import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { vendors } from "../store";

export const updateVendor = route({
  role: "manager",
  async run({ user, params, body }) {
    const vendor = await vendors.get(params.id);
    if (!vendor || vendor.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 50) {
      return badRequest();
    }
    if (vendor.lockedAt !== null) {
      return conflict();
    }
    await vendors.update(vendor.id, { name });
    await audit(user.id, "vendor.update", vendor.id);
    return noContent();
  },
});
