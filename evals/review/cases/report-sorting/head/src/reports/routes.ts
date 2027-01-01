import { Router } from "express";
import { requireUser } from "../auth/require-user";
import type { Reports } from "./reports";

export function reportRoutes(reports: Reports): Router {
  const router = Router();
  router.use(requireUser);

  router.get("/reports/:id", async (req, res) => {
    const report = await reports.findForOwner(req.params.id, req.user.id);
    if (!report) {
      res.sendStatus(404);
      return;
    }
    res.json(report);
  });

  router.get("/reports", async (req, res) => {
    res.json(await reports.listForOwner(req.user.id, req.query.sort, req.query.order));
  });

  return router;
}
