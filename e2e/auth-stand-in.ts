// A stand-in for Supabase Auth on port 8004. It signs access tokens with a key of its
// own, serves the public key to check them with, and answers the browser's
// cross-origin checks. Our three handlers sign in with one password.
import { generateKeyPairSync, sign } from "node:crypto";
import { createServer } from "node:http";
import type { IncomingMessage } from "node:http";

const PASSWORD = "e2e-password";
const HANDLERS = ["dana.whitfield", "marcus.oyelaran", "priya.raman"].map(
  (name) => `${name}@undercover.example`,
);
const HOUR = 3600;
const { privateKey, publicKey } = generateKeyPairSync("ec", {
  namedCurve: "P-256",
});
const signingKey = { alg: "ES256", kid: "e2e", use: "sig" };

function encode(value: unknown): string {
  return Buffer.from(JSON.stringify(value)).toString("base64url");
}

function session(email: string) {
  const expires = Math.floor(Date.now() / 1000) + HOUR;
  const claims = { sub: email, email, aud: "authenticated", exp: expires };
  const unsigned = `${encode({ ...signingKey, typ: "JWT" })}.${encode(claims)}`;
  const signature = sign("sha256", Buffer.from(unsigned), {
    key: privateKey,
    dsaEncoding: "ieee-p1363",
  });
  return {
    access_token: `${unsigned}.${signature.toString("base64url")}`,
    token_type: "bearer",
    expires_in: HOUR,
    expires_at: expires,
    refresh_token: email,
    user: { id: email, aud: "authenticated", email },
  };
}

async function read(request: IncomingMessage): Promise<string> {
  let text = "";
  for await (const chunk of request) text += String(chunk);
  return text;
}

function emailIn(request: IncomingMessage): string {
  const claims = request.headers.authorization?.split(".")[1] ?? "";
  return (
    JSON.parse(Buffer.from(claims, "base64url").toString()) as { email: string }
  ).email;
}

function signIn(text: string): [number, unknown] {
  const { email, password } = JSON.parse(text) as Record<string, string>;
  if (email && HANDLERS.includes(email) && password === PASSWORD)
    return [200, session(email)];
  const msg = "Invalid login credentials";
  return [400, { code: "invalid_credentials", msg }];
}

async function answer(request: IncomingMessage): Promise<[number, unknown]> {
  const path = (request.url ?? "").split("?")[0];
  switch (path) {
    case "/auth/v1/.well-known/jwks.json": {
      const key = { ...publicKey.export({ format: "jwk" }), ...signingKey };
      return [200, { keys: [key] }];
    }
    case "/auth/v1/token":
      return signIn(await read(request));
    case "/auth/v1/user":
      return [200, session(emailIn(request)).user];
    case "/auth/v1/logout":
      return [204, undefined];
    default:
      return [404, { msg: "Not found" }];
  }
}

createServer((request, response) => {
  response.setHeader("Access-Control-Allow-Origin", "*");
  response.setHeader(
    "Access-Control-Allow-Headers",
    request.headers["access-control-request-headers"] ?? "*",
  );
  if (request.method === "OPTIONS") {
    response.writeHead(204).end();
    return;
  }
  void answer(request).then(([status, body]) => {
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(body === undefined ? undefined : JSON.stringify(body));
  });
}).listen(8004, "127.0.0.1");
