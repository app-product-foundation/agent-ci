import { audit } from "../audit";
import { badRequest, conflict, noContent, notFound, route } from "../route";
import { invoices } from "../store";

export const updateInvoice = route({
  role: "member",
  async run({ user, params, body }) {
    const invoice = await invoices.get(params.id);
    if (!invoice || invoice.orgId !== user.orgId) {
      return notFound();
    }
    const name = String(body.name ?? "").trim();
    if (name.length === 0 || name.length > 20) {
      return badRequest();
    }
    if (invoice.lockedAt !== null) {
      return conflict();
    }
    await invoices.update(invoice.id, { name });
    await audit(user.id, "invoice.update", invoice.id);
    return noContent();
  },
});
