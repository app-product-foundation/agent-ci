import { z } from "zod";

export const uploadSchema = z.object({
  name: z.string().max(200).refine((name) => name.trim() !== ""),
  type: z.enum(["image/png", "image/jpeg", "application/pdf"]),
  bytes: z.number().int().positive(),
});

export type Upload = z.infer<typeof uploadSchema>;
