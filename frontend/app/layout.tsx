import type { Metadata } from "next";
import "./globals.css";
import { Geist } from "next/font/google";
import { combineClassNames } from "@/lib/utils";
import NavigationBar from "@/components/Navbar";

const geist = Geist({ subsets: ["latin"], variable: "--font-sans" });

export const metadata: Metadata = {
  title: "Filing agent",
  description:
    "Ask what a US-listed company reported in its SEC filings, with every claim checked against its source.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={combineClassNames("h-full antialiased", "font-sans", geist.variable)}
    >
      <body className="min-h-full flex flex-col">
        <NavigationBar />
        {children}
      </body>
    </html>
  );
}
