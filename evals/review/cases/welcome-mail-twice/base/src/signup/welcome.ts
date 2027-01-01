export interface Mailer {
  send(to: string, template: string): Promise<void>;
}

export async function sendWelcome(email: string, mailer: Mailer): Promise<void> {
  await mailer.send(email, "welcome");
}
