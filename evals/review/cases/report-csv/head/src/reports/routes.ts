import { Router } from "express";
import { requireUser } from "../auth/require-user";
import { reportCsv } from "./csv";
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

  router.get("/reports/:id/csv", async (req, res) => {
    const report = await reports.findById(req.params.id);
    if (!report) {
      res.sendStatus(404);
      return;
    }
    res.attachment("report.csv").type("text/csv").send(reportCsv(report));
  });

  return router;
}
