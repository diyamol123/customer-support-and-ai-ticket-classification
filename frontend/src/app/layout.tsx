import type { Metadata } from "next";
import "./globals.css";
import { ZendoraProvider } from "@/context/ZendoraContext";
import { Navbar } from "@/components/Navbar";
import { Footer } from "@/components/Footer";

export const metadata: Metadata = {
  title: "Zendora — Smart Tech & Electronics Store",
  description:
    "Zendora AI-Powered E-Commerce Platform with Integrated Intelligent Helpdesk",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="flex min-h-screen flex-col bg-white text-[#0B1733]">
        <ZendoraProvider>
          <Navbar />
          <main className="flex-1">{children}</main>
          <Footer />
        </ZendoraProvider>
      </body>
    </html>
  );
}
