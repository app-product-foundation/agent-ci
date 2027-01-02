import { randomUUID } from "node:crypto";
import { Router } from "express";
import { requireUser } from "../auth/require-user";
import type { Store } from "./store";

export function folderRoutes(store: Store): Router {
  const router = Router();

  router.post("/folders", requireUser, async (req, res) => {
    const name = String(req.body.name ?? "").trim();
    if (name === "" || name.length > 100) {
      res.sendStatus(400);
      return;
    }
    const folder = { id: randomUUID(), ownerId: req.user.id, name };
    await store.folders.put(folder);
    res.status(201).json(folder);
  });

  router.get("/folders/:id/files", requireUser, async (req, res) => {
    const folder = await store.folders.get(req.params.id);
    if (!folder || folder.ownerId !== req.user.id) {
      res.sendStatus(404);
      return;
    }
    const files = await store.files.where({ folderId: folder.id });
    res.json(files.map(({ id, name, type }) => ({ id, name, type })));
  });

  router.post("/files/:id/move", requireUser, async (req, res) => {
    const file = await store.files.get(req.params.id);
    if (!file || file.ownerId !== req.user.id) {
      res.sendStatus(404);
      return;
    }
    const folder = await store.folders.get(String(req.body.folderId));
    if (!folder) {
      res.sendStatus(400);
      return;
    }
    await store.files.put({ ...file, folderId: folder.id });
    res.sendStatus(204);
  });

  return router;
}
