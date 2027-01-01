import { checkUpload, type Upload } from "./check-upload";

export interface Storage {
  signedPutUrl(name: string, type: string, bytes: number): Promise<string>;
}

export async function createUpload(input: Upload, storage: Storage) {
  const problems = checkUpload(input);
  if (problems.length > 0) {
    return { status: 400, problems };
  }
  return { status: 201, url: await storage.signedPutUrl(input.name, input.type, input.bytes) };
}
