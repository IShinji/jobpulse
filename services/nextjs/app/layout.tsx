import type { ReactNode } from "react";

export const metadata = { title: "JobPulse (Next.js)" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <nav>
          <a href="/">岗位</a> | <a href="/account">账号</a>
        </nav>
        <main>{children}</main>
      </body>
    </html>
  );
}
