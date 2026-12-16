import { createSlice, type PayloadAction } from "@reduxjs/toolkit";

export type Filters = { q: string; source: string; city: string; online: string };
export const initialFilters: Filters = { q: "", source: "", city: "", online: "" };

const searchSlice = createSlice({
  name: "search",
  initialState: initialFilters,
  reducers: {
    filterChanged(state, a: PayloadAction<{ k: keyof Filters; v: string }>) {
      state[a.payload.k] = a.payload.v;
    },
  },
});

export const { filterChanged } = searchSlice.actions;
export const searchReducer = searchSlice.reducer;
