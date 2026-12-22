import type { MetadataRoute } from "next";

/** Lets members add the app to their home screen; iPhones only allow push from there. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Gym",
    short_name: "Gym",
    description: "Your membership, classes, events and messages from your gym.",
    start_url: "/enter",
    display: "standalone",
    background_color: "#0B0C0A",
    theme_color: "#0B0C0A",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
