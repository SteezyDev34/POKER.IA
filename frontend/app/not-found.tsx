import Link from "next/link";

export default function NotFound() {
  return (
    <div className="card narrow">
      <h1>Page introuvable</h1>
      <Link href="/">Revenir à mes mains</Link>
    </div>
  );
}
