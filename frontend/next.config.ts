import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // La compression retiendrait les réponses du coach au lieu de les afficher au fur et à mesure.
  compress: false,
};

export default nextConfig;
