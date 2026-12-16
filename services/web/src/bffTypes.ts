// 与 services/bff 共享类型：只做类型导入（编译后擦除），不引入 BFF 运行时依赖。
// 现有页面仍走 /api；切到 BFF 时用 trpc client（@trpc/client）+ 这里的类型即可。
import type { BffInputs, BffOutputs } from "../../bff/src/router.ts";

export type BffOverview = BffOutputs["overview"];
export type BffJobSearchInput = BffInputs["jobs"]["search"];
export type BffJobList = BffOutputs["jobs"]["search"];
