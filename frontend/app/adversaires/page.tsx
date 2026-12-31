import type { Metadata } from "next";
import { OpponentsScreen } from "@/components/opponents-screen";

export const metadata: Metadata = { title: "Adversaires" };

export default function Page() {
  return <OpponentsScreen />;
}
