// 專案未安裝 @types/react-dom；操作面只用到 createRoot，在此補最小型別宣告。
declare module "react-dom/client" {
  import type { ReactNode } from "react";
  export function createRoot(container: Element): { render(node: ReactNode): void; unmount(): void };
}
