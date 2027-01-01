import type { Handler } from "../http";
import { audit } from "../audit";
import { vendors } from "../store";

export const updateVendor: Handler = async (req) => {
  if (!req.user.roles.includes("manager")) {
    return { status: 403 };
  }
  const vendor = await vendors.get(req.params.id);
  if (!vendor || vendor.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 50) {
    return { status: 400 };
  }
  if (vendor.lockedAt !== null) {
    return { status: 409 };
  }
  await vendors.update(vendor.id, { name });
  await audit(req.user.id, "vendor.update", vendor.id);
  return { status: 204 };
};
