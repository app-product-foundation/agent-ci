import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { assets } from "../store";

export const updateAsset = route({
  role: "member",
  async run({ user, params, body }) {
    const asset = await assets.get(params.id);
    if (!asset || asset.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 20) {
      return badRequest();
    }
    if (asset.lockedAt !== null) {
      return conflict();
    }
    await assets.update(asset.id, { name });
    await audit(user.id, "asset.update", asset.id);
    return noContent();
  },
});
