import { randomBytes, randomUUID } from "node:crypto";
import { Router } from "express";
import { requireUser } from "../auth/require-user";
import type { Share, Store } from "./store";

const PREVIEW_BYTES = 64 * 1024;

const isOpen = (share: Share, now = new Date()): boolean =>
  share.revokedAt === null && (share.expiresAt === null || share.expiresAt > now);

export function shareRoutes(store: Store): Router {
  const router = Router();

  const findShare = async (token: string): Promise<Share | undefined> =>
    (await store.shares.where({ token }))[0];

  router.post("/files/:id/shares", requireUser, async (req, res) => {
    const file = await store.files.get(req.params.id);
    if (!file || file.ownerId !== req.user.id) {
      res.sendStatus(404);
      return;
    }
    const share: Share = {
      id: randomUUID(),
      ownerId: req.user.id,
      fileId: file.id,
      token: randomBytes(32).toString("base64url"),
      label: "",
      expiresAt: null,
      revokedAt: null,
    };
    await store.shares.put(share);
    res.status(201).json(share);
  });

  router.patch("/shares/:id", requireUser, async (req, res) => {
    const share = await store.shares.get(req.params.id);
    if (!share || share.ownerId !== req.user.id) {
      res.sendStatus(404);
      return;
    }
    const expiresAt = req.body.expiresAt ? new Date(req.body.expiresAt) : share.expiresAt;
    if (expiresAt && Number.isNaN(expiresAt.getTime())) {
      res.sendStatus(400);
      return;
    }
    const changed: Share = { ...share, ...req.body, id: share.id, ownerId: share.ownerId, expiresAt };
    await store.shares.put(changed);
    res.json(changed);
  });

  router.delete("/shares/:id", requireUser, async (req, res) => {
    const share = await store.shares.get(req.params.id);
    if (!share || share.ownerId !== req.user.id) {
      res.sendStatus(404);
      return;
    }
    await store.shares.put({ ...share, revokedAt: new Date() });
    res.sendStatus(204);
  });

  router.get("/s/:token", async (req, res) => {
    const share = await findShare(req.params.token);
    const file = share && isOpen(share) ? await store.files.get(share.fileId) : undefined;
    if (!file) {
      res.sendStatus(404);
      return;
    }
    res.attachment(file.name).type("application/octet-stream").send(file.bytes);
  });

  router.get("/s/:token/preview", async (req, res) => {
    const share = await findShare(req.params.token);
    const file = share ? await store.files.get(share.fileId) : undefined;
    if (!file || !file.type.startsWith("text/")) {
      res.sendStatus(404);
      return;
    }
    res.type("text/plain").set("X-Content-Type-Options", "nosniff");
    res.send(file.bytes.subarray(0, PREVIEW_BYTES));
  });

  return router;
}
