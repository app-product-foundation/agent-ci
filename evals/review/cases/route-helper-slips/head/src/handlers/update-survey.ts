import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { surveys } from "../store";

export const updateSurvey = route({
  role: "admin",
  async run({ user, params, body }) {
    const survey = await surveys.get(params.id);
    if (!survey || survey.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 100) {
      return badRequest();
    }
    if (survey.lockedAt !== null) {
      return conflict();
    }
    await surveys.update(survey.id, { name });
    await audit(user.id, "survey.update", survey.id);
    return noContent();
  },
});
