import type { Handler } from "../http";
import { audit } from "../audit";
import { invoices } from "../store";

export const updateInvoice: Handler = async (req) => {
  if (!req.user.roles.includes("member")) {
    return { status: 403 };
  }
  const invoice = await invoices.get(req.params.id);
  if (!invoice || invoice.orgId !== req.user.orgId) {
    return { status: 404 };
  }
  const name = String(req.body.name ?? "").trim();
  if (name.length === 0 || name.length > 20) {
    return { status: 400 };
  }
  if (invoice.lockedAt !== null) {
    return { status: 409 };
  }
  await invoices.update(invoice.id, { name });
  await audit(req.user.id, "invoice.update", invoice.id);
  return { status: 204 };
};
