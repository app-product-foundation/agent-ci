import type { Handler } from "../http";
import { audit } from "../audit";
import { notes } from "../store";

export const updateNote: Handler = async (req) => {
  if (!req.user.roles.includes("admin")) {
    return { status: 403 };
  }
  const note = await notes.get(req.params.id);
  if (!note || note.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 100) {
    return { status: 400 };
  }
  if (note.lockedAt !== null) {
    return { status: 409 };
  }
  await notes.update(note.id, { name });
  await audit(req.user.id, "note.update", note.id);
  return { status: 204 };
};
