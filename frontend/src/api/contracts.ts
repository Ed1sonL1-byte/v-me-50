import { z } from "zod";

export const recommendationSchema = z.object({
  movie_id: z.string().min(1),
  title: z.string().min(1),
  year: z.number().int().nullable(),
  genres: z.array(z.string()),
  actors: z.array(z.string()).optional(),
  directors: z.array(z.string()).optional(),
  explanation: z.string().min(1),
  evidence: z.string().min(1),
  evidence_quote: z.string().min(1),
  source_url: z.string().nullable(),
  poster_url: z.string().nullable().optional(),
  matched_metadata: z
    .array(z.object({ field: z.string(), value: z.string() }))
    .optional(),
});

export const responseSchema = z.object({
  recommendations: z.array(recommendationSchema).max(5),
  reference_movie_id: z.string().nullable().optional(),
  message: z.string().nullable().optional(),
  answer: z.string().nullable().optional(),
});

export const candidateSchema = z.object({
  movie_id: z.string(),
  title: z.string(),
  year: z.number().int().nullable(),
});

export const sessionSchema = z.object({
  user: z
    .object({ id: z.string().min(1), name: z.string().optional() })
    .nullable(),
});

const intentSchema = z.object({
  reference_title: z.string().nullable(),
  reference_year: z.number().nullable(),
  semantic_query: z.string(),
  hard_filters: z.object({
    min_year: z.number().nullable(),
    max_year: z.number().nullable(),
    max_runtime_minutes: z.number().nullable(),
    excluded_genres: z.array(z.string()),
  }),
  people: z.array(
    z.object({
      name: z.string(),
      role: z.enum(["director", "actor", "either"]),
    }),
  ),
  soft_preferences: z.object({
    prefer: z.array(z.string()),
    avoid: z.array(z.string()),
  }),
});

export const chatResponseSchema = responseSchema.extend({
  session_id: z.uuid(),
  intent: intentSchema,
});

export type ChatRequest = {
  turn_id: string;
  session_id?: string;
  use_qwen_reranking?: boolean;
} & (
  | { action: "refine"; message: string }
  | { action: "next_batch"; session_id: string }
);
export type ChatResponse = z.infer<typeof chatResponseSchema>;
export type MovieIntent = z.infer<typeof intentSchema>;
export type Recommendation = z.infer<typeof recommendationSchema>;
export type RecommendationResponse = z.infer<typeof responseSchema>;
export type ReferenceCandidate = z.infer<typeof candidateSchema>;
export type GatewayUser = NonNullable<z.infer<typeof sessionSchema>["user"]>;

/** Only navigate to ordinary web addresses, including configured relative paths. */
export function webUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value, window.location.origin);
    return ["https:", "http:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}
