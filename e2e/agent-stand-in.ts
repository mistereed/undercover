// A stand-in for the agent's service on port 8003: it records each claim the
// backend asks it to resume, and lists them at GET /calls.
import { createServer } from "node:http";

const calls: string[] = [];

createServer((request, response) => {
  const resume = /^\/claims\/([^/]+)\/resume$/.exec(request.url ?? "");
  if (request.method === "POST" && resume) {
    calls.push(resume[1]);
    response.writeHead(202, { "Content-Type": "application/json" });
    response.end(JSON.stringify({ claim_id: resume[1] }));
    return;
  }
  response.writeHead(200, { "Content-Type": "application/json" });
  response.end(JSON.stringify(calls));
}).listen(8003, "127.0.0.1");
