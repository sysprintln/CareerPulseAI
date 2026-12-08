import test from "node:test";
import assert from "node:assert/strict";
import {
  buildTopicUsage,
  filterFullyUsedTopics,
  isTopicCategoryUsed,
  markTopicCategoryUsed,
  normalizeSourceUrl,
} from "../src/components/trendingTopics.js";

const newsUrl = "https://www.example.com/story?utm_source=feed&id=12";
const memeUrl = "https://example.com/story?id=12#comments";

test("normalizes source URLs consistently and removes tracking data", () => {
  assert.equal(normalizeSourceUrl(newsUrl), "https://example.com/story?id=12");
  assert.equal(normalizeSourceUrl(memeUrl), "https://example.com/story?id=12");
});

test("each created category disables only its corresponding action", () => {
  const usage = buildTopicUsage([{ source_url: newsUrl, category: "ai_news" }]);
  assert.equal(isTopicCategoryUsed(usage, memeUrl, "ai_news"), true);
  assert.equal(isTopicCategoryUsed(usage, memeUrl, "tech_meme"), false);
});

test("topics disappear only after both news and meme categories were created", () => {
  const usage = buildTopicUsage([
    { source_url: newsUrl, category: "ai_news" },
    { source_url: memeUrl, category: "tech_meme" },
  ]);
  const items = [
    { url: newsUrl, title: "Used news and meme topic" },
    { url: "https://example.com/other", title: "Still available topic" },
  ];
  assert.deepEqual(filterFullyUsedTopics(items, usage), [items[1]]);
});

test("marking a category used is immutable and avoids duplicates", () => {
  const original = {};
  const once = markTopicCategoryUsed(original, newsUrl, "ai_news");
  const twice = markTopicCategoryUsed(once, memeUrl, "ai_news");
  assert.deepEqual(original, {});
  assert.deepEqual(twice["https://example.com/story?id=12"], ["ai_news"]);
});
