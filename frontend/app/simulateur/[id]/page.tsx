import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { SimulationScreen } from "@/components/simulation-screen";

export const metadata: Metadata = { title: "Simulation" };

export default async function Page({ params }: PageProps<"/simulateur/[id]">) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  return <SimulationScreen key={id} id={id} />;
}
