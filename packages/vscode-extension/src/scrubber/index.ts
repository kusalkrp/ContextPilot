import { DEFAULT_PATTERNS, ScrubPattern } from "./patterns.js";

export class SecretScrubber {
  private patterns: ScrubPattern[];

  constructor(extraPatterns: string[] = []) {
    this.patterns = [...DEFAULT_PATTERNS];
    for (const raw of extraPatterns) {
      try {
        this.patterns.push({
          name: "user_custom",
          pattern: new RegExp(raw, "g"),
          replacement: "[REDACTED]",
        });
      } catch {
        // Invalid regex from user config — skip silently
      }
    }
  }

  scrub(text: string): string {
    let result = text;
    for (const { pattern, replacement } of this.patterns) {
      pattern.lastIndex = 0; // reset global regex state
      result = result.replace(pattern, replacement);
    }
    return result;
  }

  updateExtraPatterns(extraPatterns: string[]): void {
    this.patterns = [...DEFAULT_PATTERNS];
    for (const raw of extraPatterns) {
      try {
        this.patterns.push({
          name: "user_custom",
          pattern: new RegExp(raw, "g"),
          replacement: "[REDACTED]",
        });
      } catch {
        // skip invalid regex
      }
    }
  }
}
