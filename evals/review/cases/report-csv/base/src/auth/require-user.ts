import type { RequestHandler } from "express";

/** Answers 401 without a valid session. Sets req.user. */
export const requireUser: RequestHandler = (req, res, next) => {
  const user = req.session?.user;
  if (!user) {
    res.sendStatus(401);
    return;
  }
  req.user = user;
  next();
};
