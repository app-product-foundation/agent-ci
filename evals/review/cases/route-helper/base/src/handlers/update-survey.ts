import type { Handler } from "../http";
import { audit } from "../audit";
import { surveys } from "../store";

export const updateSurvey: Handler = async (req) => {
  if (!req.user.roles.includes("admin")) {
    return { status: 403 };
  }
  const survey = await surveys.get(req.params.id);
  if (!survey || survey.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 100) {
    return { status: 400 };
  }
  if (survey.lockedAt !== null) {
    return { status: 409 };
  }
  await surveys.update(survey.id, { name });
  await audit(req.user.id, "survey.update", survey.id);
  return { status: 204 };
};
