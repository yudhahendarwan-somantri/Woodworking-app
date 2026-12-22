import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = { title: "Woodcraft Studio", description: "Perencanaan furnitur kayu" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id">
      <body className="font-sans text-sm antialiased">{children}</body>
    </html>
  );
}
