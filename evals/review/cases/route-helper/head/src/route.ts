import type { Handler, Request, Response } from "./http";

export const noContent = (): Response => ({ status: 204 });
export const badRequest = (): Response => ({ status: 400 });
export const notFound = (): Response => ({ status: 404 });
export const conflict = (): Response => ({ status: 409 });

/** A handler that answers 403 unless the user has the role. */
export function route(options: { role: string; run(req: Request): Promise<Response> }): Handler {
  return async (req) => {
    if (!req.user.roles.includes(options.role)) {
      return { status: 403 };
    }
    return options.run(req);
  };
}
