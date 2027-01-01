import { sendWelcome, type Mailer } from "./welcome";

export interface SignupEvent {
  id: string;
  customer: { id: string; email: string };
}

export interface Workspaces {
  /** Creates the workspace, or returns when it exists. */
  ensure(customerId: string): Promise<void>;
}

export async function onSignup(
  event: SignupEvent,
  deps: { workspaces: Workspaces; mailer: Mailer },
): Promise<{ status: number }> {
  await deps.workspaces.ensure(event.customer.id);
  await sendWelcome(event.customer.email, deps.mailer);
  return { status: 204 };
}
