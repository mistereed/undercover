// A stand-in for the judge on port 8005. It answers OpenRouter's Decisions endpoint:
// a B when the agent made the handler's decision, and an F when it didn't.
import { createServer } from "node:http";

interface Asked {
  state: { handler: { decision: string }; agent: { decision: string } };
}

function verdict({ state }: Asked) {
  const agrees = state.handler.decision === state.agent.decision;
  return {
    answers: {
      grade: {
        type: "score",
        score: agrees ? 1.9 : 0.2,
        probabilities: agrees
          ? { 0: 0.05, 1: 0.15, 2: 0.65, 3: 0.15 }
          : { 0: 0.85, 1: 0.1, 2: 0.05, 3: 0 },
      },
      same_grounds: { type: "noul", noul: agrees ? 0.9 : 0.1 },
      same_section: { type: "noul", noul: 0.3 },
    },
    model: "typesafe/jev-1.13",
    usage: { input_tokens: 500, output_tokens: 3, cost: 0.0004 },
  };
}

createServer((request, response) => {
  if (request.url !== "/api/alpha/decisions") {
    response.writeHead(200).end();
    return;
  }
  let text = "";
  request.on("data", (chunk: Buffer) => {
    text += chunk.toString();
  });
  request.on("end", () => {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(verdict(JSON.parse(text) as Asked)));
  });
}).listen(8005, "127.0.0.1");
