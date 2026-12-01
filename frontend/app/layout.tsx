import type { Metadata, Viewport } from "next";
import { Atkinson_Hyperlegible_Mono, Atkinson_Hyperlegible_Next } from "next/font/google";

import { ThemeProvider } from "@/components/providers/ThemeProvider";
import { Toaster } from "@/components/ui/toaster";

import "./globals.css";

// Atkinson Hyperlegible (Braille Institute): lettere che non si confondono,
// leggibili da lontano e di sfuggita, come serve allo chef in linea.
const atkinson = Atkinson_Hyperlegible_Next({
  subsets: ["latin"],
  variable: "--font-atkinson",
  display: "swap",
  weight: ["400", "500", "600", "700", "800"],
});

// Solo per cronometri e durate: cifre a larghezza fissa che non "ballano".
const atkinsonMono = Atkinson_Hyperlegible_Mono({
  subsets: ["latin"],
  variable: "--font-atkinson-mono",
  display: "swap",
  weight: ["400", "500", "600", "700"],
});

export const metadata: Metadata = {
  title: "Humamy Sous-chef",
  description:
    "Agente AI per cucine professionali: RAG sulle ricette, timer vocali e timeline di produzione in tempo reale.",
};

export const viewport: Viewport = {
  themeColor: "#00664a",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="it"
      suppressHydrationWarning
      className={`${atkinson.variable} ${atkinsonMono.variable}`}
    >
      <body className="min-h-dvh font-sans">
        <ThemeProvider>
          {children}
          <Toaster />
        </ThemeProvider>
      </body>
    </html>
  );
}
