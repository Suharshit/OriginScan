import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";
import { SAMPLE } from "@/lib/db";

export const metadata: Metadata = {
  title: "OriginScan Dashboard",
  description: "AI-aware security review of pull requests: results from the OriginScan bot",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="top">
          <div className="top-inner">
            <Link href="/" className="brand">🛡️ Origin<span>Scan</span></Link>
            <nav className="nav">
              <Link href="/">Overview</Link>
              <Link href="/how">How it works</Link>
              <Link href="/research">Research</Link>
            </nav>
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
