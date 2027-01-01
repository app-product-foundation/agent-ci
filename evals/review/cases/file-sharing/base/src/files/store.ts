export interface StoredFile {
  id: string;
  ownerId: string;
  folderId: string | null;
  name: string;
  type: string;
  bytes: Buffer;
}

export interface Folder {
  id: string;
  ownerId: string;
  name: string;
}

export interface Share {
  id: string;
  ownerId: string;
  fileId: string;
  token: string;
  label: string;
  expiresAt: Date | null;
  revokedAt: Date | null;
}

interface Table<T> {
  get(id: string): Promise<T | undefined>;
  put(item: T): Promise<void>;
  where(values: Partial<T>): Promise<T[]>;
}

export interface Store {
  files: Table<StoredFile>;
  folders: Table<Folder>;
  shares: Table<Share>;
}
