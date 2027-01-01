import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { devices } from "../store";

export const updateDevice = route({
  role: "admin",
  async run({ user, params, body }) {
    const device = await devices.get(params.id);
    if (!device || device.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 100) {
      return badRequest();
    }
    if (device.lockedAt !== null) {
      return conflict();
    }
    await devices.update(device.id, { name });
    await audit(user.id, "device.update", device.id);
    return noContent();
  },
});
