import { uploadSchema } from "./upload-schema";

export interface Storage {
  signedPutUrl(name: string, type: string, bytes: number): Promise<string>;
}

export async function createUpload(input: unknown, storage: Storage) {
  const parsed = uploadSchema.safeParse(input);
  if (!parsed.success) {
    return { status: 400, problems: parsed.error.issues.map((issue) => String(issue.path[0])) };
  }
  const { name, type, bytes } = parsed.data;
  return { status: 201, url: await storage.signedPutUrl(name, type, bytes) };
}
