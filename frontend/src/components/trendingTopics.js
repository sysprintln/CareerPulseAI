const TRACKING_PARAMS = new Set(["fbclid", "gclid", "mc_cid", "mc_eid"]);

export function normalizeSourceUrl(value) {
  if (!value) return "";
  try {
    const url = new URL(value);
    const host = url.hostname.toLowerCase().replace(/^www\./, "");
    const path = url.pathname.replace(/\/$/, "") || "/";
    const params = [...url.searchParams.entries()]
      .filter(([key]) => !key.toLowerCase().startsWith("utm_") && !TRACKING_PARAMS.has(key.toLowerCase()))
      .sort(([a], [b]) => a.localeCompare(b));
    const query = new URLSearchParams(params).toString();
    return `${url.protocol.toLowerCase()}//${host}${path}${query ? `?${query}` : ""}`.toLowerCase();
  } catch {
    return value.trim().replace(/\/$/, "").toLowerCase();
  }
}

export function buildTopicUsage(items = []) {
  return items.reduce((usage, item) => {
    const key = normalizeSourceUrl(item.source_url);
    if (key && item.category) {
      usage[key] = [...(usage[key] || []), item.category];
    }
    return usage;
  }, {});
}

export function isTopicCategoryUsed(usage, sourceUrl, category) {
  return (usage[normalizeSourceUrl(sourceUrl)] || []).includes(category);
}

export function filterFullyUsedTopics(items = [], usage = {}) {
  return items.filter((item) => {
    const categories = usage[normalizeSourceUrl(item.url)] || [];
    return !(categories.includes("ai_news") && categories.includes("tech_meme"));
  });
}

export function markTopicCategoryUsed(usage, sourceUrl, category) {
  const key = normalizeSourceUrl(sourceUrl);
  if (!key) return usage;
  const categories = usage[key] || [];
  return categories.includes(category)
    ? usage
    : { ...usage, [key]: [...categories, category] };
}
