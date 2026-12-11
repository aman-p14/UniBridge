import type { MetadataRoute } from "next";

import { sitemapFor } from "@/lib/crawling";

export default function sitemap(): MetadataRoute.Sitemap {
  return sitemapFor(process.env);
}
