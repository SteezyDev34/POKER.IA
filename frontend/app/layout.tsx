import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "POKER.IA", template: "%s · POKER.IA" },
  description: "Révision de mains de poker, après la session",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="fr">
      <body>
        <header className="site-header">
          <Link href="/" className="brand">
            POKER.IA
          </Link>
          <nav>
            <Link href="/">Mes mains</Link>
            <Link href="/simulateur">Simulateur</Link>
            <Link href="/adversaires">Adversaires</Link>
            <Link href="/ranges">Ranges</Link>
            <Link href="/lexique">Lexique</Link>
            <Link href="/reglages">Réglages</Link>
          </nav>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
