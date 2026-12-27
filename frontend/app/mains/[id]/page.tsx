import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { HandReview } from "@/components/hand-review";

export const metadata: Metadata = { title: "Revue de main" };

export default async function Page({ params }: PageProps<"/mains/[id]">) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  // La clé repart de zéro à chaque main : position du replayer, joueur choisi, brouillon du chat.
  return <HandReview key={id} handId={id} />;
}
