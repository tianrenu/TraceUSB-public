import type { I18nKey } from "./catalog";

type Translate = (
  key: I18nKey,
  values?: Record<string, string | number>
) => string;

const RUNTIME_SETTINGS_WARNING_KEYS: Record<string, I18nKey> = {
  "runtime_settings.json is invalid; using fallback active case.":
    "settings.runtimeWarningInvalidJson",
  "runtime_settings.json cannot be read; using fallback active case.":
    "settings.runtimeWarningUnreadable",
  "runtime_settings.json must be a JSON object; using fallback active case.":
    "settings.runtimeWarningNonObject",
  "No readable case exists under TRACEUSB_HOME/cases; no active case is selected.":
    "settings.runtimeWarningNoCases",
  "Persisted active_case_id is not available under current TRACEUSB_HOME.":
    "settings.runtimeWarningMissingActiveCase"
};

export function localizedRuntimeSettingsWarning(
  warning: string,
  t: Translate
): string {
  const key = RUNTIME_SETTINGS_WARNING_KEYS[warning];
  return key ? t(key) : t("settings.runtimeWarningUnknown");
}
