const MAX_BYTES = 20 * 1024 * 1024;
const TYPES = ["image/png", "image/jpeg", "application/pdf"];

export interface Upload {
  name: string;
  type: string;
  bytes: number;
}

export function checkUpload(upload: Upload): string[] {
  const problems: string[] = [];
  if (upload.name.trim() === "" || upload.name.length > 200) {
    problems.push("name");
  }
  if (!TYPES.includes(upload.type)) {
    problems.push("type");
  }
  if (!Number.isInteger(upload.bytes) || upload.bytes <= 0 || upload.bytes > MAX_BYTES) {
    problems.push("bytes");
  }
  return problems;
}
