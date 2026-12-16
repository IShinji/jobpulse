import { createApi, fakeBaseQuery } from "@reduxjs/toolkit/query/react";
import { fetchJobs, type JobSummary } from "../api";
import type { Filters } from "./searchSlice";

// 复用 api.ts 的 fetchJobs，保证请求 URL 与原实现完全一致。
export const jobsApi = createApi({
  reducerPath: "jobsApi",
  baseQuery: fakeBaseQuery<string>(),
  endpoints: (b) => ({
    searchJobs: b.query<JobSummary[], Filters>({
      queryFn: async (f) => {
        try {
          return { data: (await fetchJobs(f)).items };
        } catch (e) {
          return { error: String(e) };
        }
      },
    }),
  }),
});

export const { useLazySearchJobsQuery } = jobsApi;
