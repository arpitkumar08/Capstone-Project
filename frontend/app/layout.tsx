import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = { title: "ProcureIQ · Procurement", description: "Secure procurement opportunities, submissions, evaluation, and awards" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
