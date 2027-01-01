import { randomUUID } from "node:crypto";
import { Router } from "express";
import { requireUser } from "../auth/require-user";
import { isPublicHost } from "./public-address";
import type { Store } from "./store";

const MAX_BYTES = 10 * 1024 * 1024;

async function download(url: URL): Promise<{ type: string; bytes: Buffer } | undefined> {
  const response = await fetch(url, { signal: AbortSignal.timeout(10_000) });
  if (!response.ok || !response.body) {
    return undefined;
  }
  const chunks: Uint8Array[] = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > MAX_BYTES) {
      return undefined;
    }
    chunks.push(chunk);
  }
  return { type: response.headers.get("content-type") ?? "application/octet-stream", bytes: Buffer.concat(chunks) };
}

export function importRoutes(store: Store): Router {
  const router = Router();

  router.post("/files/import", requireUser, async (req, res) => {
    let url: URL;
    try {
      url = new URL(String(req.body.url));
    } catch {
      res.sendStatus(400);
      return;
    }
    if (url.protocol !== "https:" || !(await isPublicHost(url.hostname).catch(() => false))) {
      res.sendStatus(400);
      return;
    }
    const content = await download(url).catch(() => undefined);
    if (!content) {
      res.sendStatus(422);
      return;
    }
    const name = decodeURIComponent(url.pathname.split("/").pop() || "file").slice(0, 200);
    const file = { id: randomUUID(), ownerId: req.user.id, folderId: null, name, ...content };
    await store.files.put(file);
    res.status(201).json({ id: file.id, name: file.name, type: file.type });
  });

  return router;
}
