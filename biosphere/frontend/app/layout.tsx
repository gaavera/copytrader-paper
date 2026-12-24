import type { Metadata } from "next";

import "@fontsource-variable/inter";
import "@fontsource-variable/newsreader";
import "./globals.css";

import { Shell } from "@/components/Shell";
import { SessionProvider } from "@/components/session";

export const metadata: Metadata = {
  title: "BIOSPHERE",
  description: "Plataforma de ingeniería de sistemas biológicos: invernadero simulado y control",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <body>
        <SessionProvider>
          <Shell>{children}</Shell>
        </SessionProvider>
      </body>
    </html>
  );
}
