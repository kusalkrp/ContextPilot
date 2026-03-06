import { describe, it, expect, beforeEach } from "vitest";
import { SecretScrubber } from "../src/scrubber/index.js";

describe("SecretScrubber", () => {
  let scrubber: SecretScrubber;

  beforeEach(() => {
    scrubber = new SecretScrubber();
  });

  // ── AWS credentials ────────────────────────────────────────────────────────

  it("redacts AWS access keys", () => {
    const input = "key=AKIAIOSFODNN7EXAMPLE123";
    const result = scrubber.scrub(input);
    expect(result).not.toContain("AKIAIOSFODNN7EXAMPLE123");
    expect(result).toContain("[REDACTED_AWS_KEY]");
  });

  // ── Generic API keys ───────────────────────────────────────────────────────

  it("redacts OpenAI-style API keys", () => {
    const input = "Authorization: Bearer sk-abcdefghijklmnopqrstuvwxyz123456";
    const result = scrubber.scrub(input);
    expect(result).not.toContain("sk-abcdefghijklmnopqrstuvwxyz123456");
  });

  it("does not redact short sk- strings", () => {
    const input = "sk-short";
    const result = scrubber.scrub(input);
    // Too short to match pattern (< 32 chars after sk-)
    expect(result).toBe(input);
  });

  // ── JWTs ──────────────────────────────────────────────────────────────────

  it("redacts JWT tokens", () => {
    const jwt =
      "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" +
      ".eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ" +
      ".SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c";
    const result = scrubber.scrub(`token: ${jwt}`);
    expect(result).toContain("[REDACTED_JWT]");
    expect(result).not.toContain("eyJhbGci");
  });

  // ── Connection strings ─────────────────────────────────────────────────────

  it("redacts postgresql connection strings", () => {
    const input = "url=postgresql://admin:s3cr3t@localhost:5432/mydb";
    const result = scrubber.scrub(input);
    expect(result).toContain("[REDACTED_CONN_STR]");
    expect(result).not.toContain("s3cr3t");
  });

  it("redacts mongodb connection strings", () => {
    const input = "mongodb://user:password@cluster.mongodb.net/db";
    const result = scrubber.scrub(input);
    expect(result).toContain("[REDACTED_CONN_STR]");
  });

  // ── GitHub tokens ──────────────────────────────────────────────────────────

  it("redacts GitHub personal access tokens", () => {
    const input = "GITHUB_TOKEN=ghp_aBcDeFgHiJkLmNoPqRsTuVwXyZ123456789";
    const result = scrubber.scrub(input);
    expect(result).toContain("[REDACTED_GITHUB_TOKEN]");
    expect(result).not.toContain("ghp_");
  });

  it("redacts GitHub fine-grained tokens", () => {
    const input = "token: ghu_aBcDeFgHiJkLmNoPqRsTuVwXyZ123456789abc";
    const result = scrubber.scrub(input);
    expect(result).toContain("[REDACTED_GITHUB_TOKEN]");
  });

  // ── Private keys ───────────────────────────────────────────────────────────

  it("redacts PEM private key blocks", () => {
    const input = `-----BEGIN RSA PRIVATE KEY-----
MIIEpAIBAAKCAQEA0Z3VS5JJcds3xHn/ygWep4PAtEsHAA==
-----END RSA PRIVATE KEY-----`;
    const result = scrubber.scrub(input);
    expect(result).toContain("[REDACTED_PRIVATE_KEY]");
    expect(result).not.toContain("MIIEpA");
  });

  // ── Clean content passes through ───────────────────────────────────────────

  it("does not modify clean code", () => {
    const input = "def authenticate(user: str, password: str) -> bool:\n    return check_hash(password)";
    const result = scrubber.scrub(input);
    expect(result).toBe(input);
  });

  it("does not modify normal log output", () => {
    const input = "Server started on port 3000 in development mode";
    expect(scrubber.scrub(input)).toBe(input);
  });

  // ── Multiple secrets in one string ────────────────────────────────────────

  it("redacts multiple secrets in one scrub call", () => {
    const input = [
      "AKIAIOSFODNN7EXAMPLE123",
      "postgresql://admin:s3cr3t@host/db",
    ].join(" and ");
    const result = scrubber.scrub(input);
    expect(result).toContain("[REDACTED_AWS_KEY]");
    expect(result).toContain("[REDACTED_CONN_STR]");
  });

  // ── User-defined extra patterns ────────────────────────────────────────────

  it("applies user-defined extra patterns", () => {
    const custom = new SecretScrubber(["MY_SECRET_\\w+"]);
    const result = custom.scrub("config MY_SECRET_TOKEN=hello");
    expect(result).toContain("[REDACTED]");
    expect(result).not.toContain("MY_SECRET_TOKEN");
  });

  it("ignores invalid regex in extra patterns", () => {
    // Should not throw
    expect(() => new SecretScrubber(["[invalid(regex"])).not.toThrow();
  });

  it("updateExtraPatterns replaces custom patterns", () => {
    scrubber.updateExtraPatterns(["CUSTOM_\\w+"]);
    expect(scrubber.scrub("CUSTOM_VALUE")).toContain("[REDACTED]");
    scrubber.updateExtraPatterns([]);
    // After clearing, CUSTOM_ should no longer be redacted (only defaults apply)
    const result = scrubber.scrub("CUSTOM_VALUE");
    expect(result).toBe("CUSTOM_VALUE");
  });

  // ── Performance ────────────────────────────────────────────────────────────

  it("scrubs 10KB of text in under 5ms", () => {
    const content = "safe content without secrets ".repeat(400); // ~11KB
    const start = performance.now();
    scrubber.scrub(content);
    const elapsed = performance.now() - start;
    expect(elapsed).toBeLessThan(5);
  });
});
