import type { Handler } from "../http";
import { audit } from "../audit";
import { devices } from "../store";

export const updateDevice: Handler = async (req) => {
  if (!req.user.roles.includes("admin")) {
    return { status: 403 };
  }
  const device = await devices.get(req.params.id);
  if (!device || device.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 100) {
    return { status: 400 };
  }
  if (device.lockedAt !== null) {
    return { status: 409 };
  }
  await devices.update(device.id, { name });
  await audit(req.user.id, "device.update", device.id);
  return { status: 204 };
};
