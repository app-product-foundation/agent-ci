/** Writes to the audit log, which customers can read and which we must keep for two years. */
export async function audit(userId: string, action: string, targetId: string): Promise<void> {
  console.log(JSON.stringify({ audit: true, userId, action, targetId, at: new Date().toISOString() }));
}
