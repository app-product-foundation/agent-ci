import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { notes } from "../store";

export const updateNote = route({
  role: "admin",
  async run({ user, params, body }) {
    const note = await notes.get(params.id);
    if (!note || note.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 100) {
      return badRequest();
    }
    if (note.lockedAt !== null) {
      return conflict();
    }
    await notes.update(note.id, { name });
    await audit(user.id, "note.update", note.id);
    return noContent();
  },
});
