import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { SimulationBanner } from "@/components/SimulationBanner";

export const metadata: Metadata = {
  title: "OffPeak — Turn quiet tables into revenue",
  description: "A revenue intelligence platform that helps restaurants turn off-peak capacity into incremental revenue, while giving diners access to better-value dining.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col">
        <AuthProvider>
          <SimulationBanner />
          <div className="flex-1 flex flex-col">{children}</div>
        </AuthProvider>
      </body>
    </html>
  );
}
