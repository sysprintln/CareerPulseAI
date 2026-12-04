import { reddit } from "@devvit/web/server";
import { createServer, getServerPort } from "@devvit/web/server";
import type { IncomingMessage, ServerResponse } from "node:http";

const MAX_BODY_BYTES = 64 * 1024;

type SubmitBody = {
  title?: unknown;
  body?: unknown;
  subreddit?: unknown;
};

async function readBody(request: IncomingMessage): Promise<SubmitBody> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request) {
    const buffer = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    size += buffer.length;
    if (size > MAX_BODY_BYTES) throw new Error("Request body is too large.");
    chunks.push(buffer);
  }
  return JSON.parse(Buffer.concat(chunks).toString("utf8")) as SubmitBody;
}

function respond(response: ServerResponse, status: number, data: unknown): void {
  const body = JSON.stringify(data);
  response.writeHead(status, {
    "Content-Type": "application/json",
    "Content-Length": Buffer.byteLength(body),
  });
  response.end(body);
}

async function handler(request: IncomingMessage, response: ServerResponse): Promise<void> {
  if (request.method !== "POST" || request.url?.split("?")[0] !== "/external/submit-post") {
    respond(response, 404, { error: "Not found." });
    return;
  }

  try {
    const input = await readBody(request);
    const title = typeof input.title === "string" ? input.title.trim() : "";
    const body = typeof input.body === "string" ? input.body.trim() : "";
    const requestedSubreddit = typeof input.subreddit === "string" ? input.subreddit.trim().replace(/^r\//, "") : "";
    if (!title || !body || !requestedSubreddit) {
      respond(response, 400, { error: "title, body, and subreddit are required." });
      return;
    }

    const post = await reddit.submitPost({ subredditName: requestedSubreddit, title: title.slice(0, 300), text: body });
    respond(response, 200, {
      status: "published",
      id: post.id,
      url: post.url,
      subreddit: requestedSubreddit,
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Devvit could not submit the Reddit post.";
    console.error("Devvit Reddit submit failed", error);
    respond(response, 500, { error: message });
  }
}

const server = createServer(handler);
server.on("error", (error) => console.error("Devvit server error", error));
server.listen(getServerPort());
