export interface User {
  id: string;
  orgId: string;
  roles: string[];
}

export interface Request {
  user: User;
  params: { id: string };
  body: Record<string, unknown>;
}

export interface Response {
  status: number;
}

export type Handler = (req: Request) => Promise<Response>;
