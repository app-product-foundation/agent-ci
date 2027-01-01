import type { Handler } from "../http";
import { audit } from "../audit";
import { assets } from "../store";

export const updateAsset: Handler = async (req) => {
  if (!req.user.roles.includes("member")) {
    return { status: 403 };
  }
  const asset = await assets.get(req.params.id);
  if (!asset || asset.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 20) {
    return { status: 400 };
  }
  if (asset.lockedAt !== null) {
    return { status: 409 };
  }
  await assets.update(asset.id, { name });
  await audit(req.user.id, "asset.update", asset.id);
  return { status: 204 };
};
