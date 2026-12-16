// 与 services/web/api/query.ts 返回结构对应；同时用于输出校验与前端类型推导。
import { z } from "zod";

const nameCount = z.object({ name: z.string(), count: z.number() });

export const statsSchema = z.object({
  total: z.number(), online: z.number(), bySource: z.array(nameCount), byCity: z.array(nameCount),
});

export const jobListItem = z.object({
  key: z.string(), source: z.string(), title: z.string(),
  cities: z.array(z.string()).nullable(), category: z.string().nullable(),
  online: z.boolean(), published_at: z.string().nullable(),
});

export const jobSearchResult = z.object({ items: z.array(jobListItem) });

export const jobDetail = jobListItem.extend({
  code: z.string().nullish(), state: z.string().nullish(), country: z.string().nullish(),
  recruit_type: z.string().nullish(), description: z.string().nullish(), requirement: z.string().nullish(),
  url: z.string().nullish(), first_seen_at: z.string().nullish(), last_seen_at: z.string().nullish(),
});

export const trendsSchema = z.object({
  metric: z.enum(["active", "new"]),
  directions: z.array(z.string()),
  points: z.array(z.object({ week: z.string(), skill: z.string(), count: z.number() })),
});
