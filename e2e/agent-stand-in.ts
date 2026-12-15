// A stand-in for the agent's service on port 8003: it records every request the
// backend makes to it, with its path and body, and lists them at GET /calls.
import { createServer } from "node:http";

interface Call {
  path: string;
  body: unknown;
}

const calls: Call[] = [];

createServer((request, response) => {
  if (request.method !== "POST") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(calls));
    return;
  }
  let text = "";
  request.on("data", (chunk: Buffer) => {
    text += chunk.toString();
  });
  request.on("end", () => {
    const body: unknown = text ? JSON.parse(text) : null;
    calls.push({ path: request.url ?? "", body });
    response.writeHead(202, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body ?? {}));
  });
}).listen(8003, "127.0.0.1");
