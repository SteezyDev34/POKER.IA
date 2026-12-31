import type { Metadata } from "next";
import { RangesScreen } from "@/components/ranges-screen";

export const metadata: Metadata = { title: "Ranges" };

export default function Page() {
  return <RangesScreen />;
}
