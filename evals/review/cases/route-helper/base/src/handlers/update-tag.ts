import type { Handler } from "../http";
import { audit } from "../audit";
import { tags } from "../store";

export const updateTag: Handler = async (req) => {
  if (!req.user.roles.includes("member")) {
    return { status: 403 };
  }
  const tag = await tags.get(req.params.id);
  if (!tag || tag.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 20) {
    return { status: 400 };
  }
  if (tag.lockedAt !== null) {
    return { status: 409 };
  }
  await tags.update(tag.id, { name });
  await audit(req.user.id, "tag.update", tag.id);
  return { status: 204 };
};
