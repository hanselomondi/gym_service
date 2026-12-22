import type { Metadata } from "next";
import { Archivo, Inter, JetBrains_Mono } from "next/font/google";

import { ConfirmProvider } from "@/components/ui/confirm-dialog";

import "./globals.css";

// Archivo's width axis gives the wide display headlines (font-stretch: 125%).
const archivo = Archivo({ subsets: ["latin"], axes: ["wdth"], variable: "--font-archivo" });
const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains" });

export const metadata: Metadata = {
  title: { default: "Gym Platform", template: "%s · Gym Platform" },
  description: "Memberships, payments, door access and schedules for gyms.",
  icons: { apple: "/apple-icon-180.png" },
  appleWebApp: { capable: true, title: "Gym", statusBarStyle: "black-translucent" },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${archivo.variable} ${inter.variable} ${jetbrains.variable} h-full antialiased`}
    >
      <body className="min-h-full bg-ground font-sans text-ink">
        <ConfirmProvider>{children}</ConfirmProvider>
      </body>
    </html>
  );
}
