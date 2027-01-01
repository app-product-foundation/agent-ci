export interface Digest {
  id: string;
  subject: string;
  html: string;
  recipients: string[];
}

export interface Mailer {
  send(to: string, subject: string, html: string): Promise<void>;
}

export interface Digests {
  /** Digests that are due and not marked as sent. The scheduler calls sendDue every 10 minutes. */
  due(): Promise<Digest[]>;
  markSent(id: string): Promise<void>;
}

export async function sendDue(digests: Digests, mailer: Mailer): Promise<void> {
  for (const digest of await digests.due()) {
    await Promise.allSettled(
      digest.recipients.map((to) => mailer.send(to, digest.subject, digest.html)),
    );
    await digests.markSent(digest.id);
  }
}
