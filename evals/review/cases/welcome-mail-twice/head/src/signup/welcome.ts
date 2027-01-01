export interface Mailer {
  send(to: string, template: string): Promise<void>;
}

const welcomed = new Set<string>();

export async function sendWelcome(email: string, mailer: Mailer): Promise<void> {
  if (welcomed.has(email)) {
    return;
  }
  await mailer.send(email, "welcome");
  welcomed.add(email);
}
