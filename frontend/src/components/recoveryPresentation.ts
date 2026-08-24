export function safeReadDiagnostic(rawError: string | null | undefined): string {
  const normalized = (rawError ?? "").replace(/[\u0000-\u001f\u007f]+/g, " ").trim();
  const status = normalized.match(/(?:\bhttp\s*)?\b([45]\d{2})\b/i)?.[1];
  if (status) {
    return `read_failed_http_${status}`;
  }
  if (/case[^\n]{0,80}(?:mismatch|does not match)|identity[^\n]{0,80}mismatch/i.test(normalized)) {
    return "read_case_identity_mismatch";
  }
  return "read_failed";
}
