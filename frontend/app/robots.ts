import type { MetadataRoute } from "next";

import { robotsFor } from "@/lib/crawling";

export default function robots(): MetadataRoute.Robots {
  return robotsFor(process.env);
}
