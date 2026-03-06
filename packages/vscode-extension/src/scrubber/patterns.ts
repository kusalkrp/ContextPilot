/**
 * Secret scrubbing patterns.
 * All patterns must match and replace in < 0.5ms total (synchronous, regex only).
 * User can add extra patterns via settings.json > contextpilot.additionalRedactPatterns
 */

export interface ScrubPattern {
  name: string;
  pattern: RegExp;
  replacement: string;
}

export const DEFAULT_PATTERNS: ScrubPattern[] = [
  {
    name: "aws_access_key",
    pattern: /AKIA[0-9A-Z]{16}/g,
    replacement: "[REDACTED_AWS_KEY]",
  },
  {
    name: "aws_secret_key",
    pattern: /(?<=[^A-Za-z0-9])[A-Za-z0-9/+=]{40}(?=[^A-Za-z0-9])/g,
    replacement: "[REDACTED_AWS_SECRET]",
  },
  {
    name: "generic_api_key",
    pattern: /\bsk-[a-zA-Z0-9]{32,}\b/g,
    replacement: "[REDACTED_API_KEY]",
  },
  {
    name: "jwt",
    pattern: /eyJ[A-Za-z0-9+/]{20,}\.[A-Za-z0-9+/]{20,}\.[A-Za-z0-9+/_-]{20,}/g,
    replacement: "[REDACTED_JWT]",
  },
  {
    name: "connection_string",
    pattern: /(?:postgresql|mysql|mongodb|redis):\/\/[^:]+:[^@]+@[^\s"']+/gi,
    replacement: "[REDACTED_CONN_STR]",
  },
  {
    name: "bearer_token",
    pattern: /Bearer\s+[A-Za-z0-9+/=._-]{20,}/gi,
    replacement: "Bearer [REDACTED_TOKEN]",
  },
  {
    name: "private_key_block",
    pattern: /-----BEGIN[A-Z ]+PRIVATE KEY-----[\s\S]+?-----END[A-Z ]+PRIVATE KEY-----/g,
    replacement: "[REDACTED_PRIVATE_KEY]",
  },
  {
    name: "github_token",
    pattern: /gh[pousr]_[A-Za-z0-9]{36,}/g,
    replacement: "[REDACTED_GITHUB_TOKEN]",
  },
];
