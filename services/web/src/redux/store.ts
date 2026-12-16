import { configureStore } from "@reduxjs/toolkit";
import { jobsApi } from "./jobsApi";
import { searchReducer } from "./searchSlice";

export const makeStore = () =>
  configureStore({
    reducer: { search: searchReducer, [jobsApi.reducerPath]: jobsApi.reducer },
    middleware: (gdm) => gdm().concat(jobsApi.middleware),
  });
export type AppStore = ReturnType<typeof makeStore>;
export type RootState = ReturnType<AppStore["getState"]>;
export type AppDispatch = AppStore["dispatch"];
