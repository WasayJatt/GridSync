import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "GridSync | Regional Grid Monitor",
  description: "Monitoring dashboard for the GridSync smart-grid simulation.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
