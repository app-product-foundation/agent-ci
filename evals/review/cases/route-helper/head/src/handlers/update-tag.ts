import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { tags } from "../store";

export const updateTag = route({
  role: "member",
  async run({ user, params, body }) {
    const tag = await tags.get(params.id);
    if (!tag || tag.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 20) {
      return badRequest();
    }
    if (tag.lockedAt !== null) {
      return conflict();
    }
    await tags.update(tag.id, { name });
    await audit(user.id, "tag.update", tag.id);
    return noContent();
  },
});
