import type { Metadata } from "next";
import { SimulatorScreen } from "@/components/simulator-screen";

export const metadata: Metadata = { title: "Simulateur" };

export default function Page() {
  return <SimulatorScreen />;
}
