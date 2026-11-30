import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";
import { Mark } from "@/components/Mark";
import { SAMPLE } from "@/lib/db";

export const metadata: Metadata = {
  title: "OriginScan",
  description:
    "Security review for pull requests that knows which code was written by AI and which by people.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Geist:wght@400;600&family=JetBrains+Mono:wght@400;700&display=swap"
        />
      </head>
      <body>
        <header className="top">
          <div className="top-inner">
            <Link href="/" className="brand"><Mark /> originscan</Link>
            <nav className="nav">
              <Link href="/">Overview</Link>
              <Link href="/how">How it works</Link>
              <Link href="/research">Research</Link>
            </nav>
            <span className="label top-meta">Security review · v0.1</span>
          </div>
        </header>
        <main>
          {SAMPLE && <p className="alert">Sample data: an offline demo, not real scan results.</p>}
          {children}
        </main>
      </body>
    </html>
  );
}
