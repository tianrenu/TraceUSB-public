import type {
  SystemReadinessCheck,
  SystemReadinessGuidance,
  SystemReadinessResponse
} from "../api/client";
import type { I18nKey } from "./catalog";

type Translate = (
  key: I18nKey,
  values?: Record<string, string | number>
) => string;

const CHECK_LABEL_KEYS: Record<string, I18nKey> = {
  manifest_verified: "settings.readiness.check.manifest",
  runtime_embedded: "settings.readiness.check.runtime",
  traceusb_home_resolved: "settings.readiness.check.home",
  cases_under_home: "settings.readiness.check.cases",
  config_hygiene: "settings.readiness.check.config",
  minimax_bool_only: "settings.readiness.check.minimax",
  admin_reviewed: "settings.readiness.check.admin"
};

const GUIDANCE_TITLE_KEYS: Record<string, I18nKey> = {
  package_manifest: "settings.readiness.guidance.manifestTitle",
  embedded_runtime: "settings.readiness.guidance.runtimeTitle",
  config_hygiene: "settings.readiness.guidance.configTitle",
  minimax_configuration: "settings.readiness.guidance.minimaxTitle",
  admin_permission: "settings.readiness.guidance.adminTitle",
  real_ssd_handoff_evidence: "settings.readiness.guidance.ssdTitle",
  operator_workflow_next: "settings.readiness.guidance.workflowTitle"
};

export function localizedReadinessCheckLabel(
  item: SystemReadinessCheck,
  t: Translate
): string {
  const key = CHECK_LABEL_KEYS[item.id];
  return key ? t(key) : item.label;
}

export function localizedReadinessGuidanceTitle(
  item: SystemReadinessGuidance,
  t: Translate
): string {
  const key = GUIDANCE_TITLE_KEYS[item.id];
  return key ? t(key) : item.title;
}

export function localizedReadinessGuidanceAction(
  item: SystemReadinessGuidance,
  readiness: SystemReadinessResponse,
  t: Translate
): string {
  switch (item.id) {
    case "package_manifest":
      return readiness.manifest.verified
        ? t("settings.readiness.guidance.manifestPass")
        : t("settings.readiness.guidance.manifestWarning");
    case "embedded_runtime":
      return readiness.runtime.is_embedded
        ? t("settings.readiness.guidance.runtimePass")
        : t("settings.readiness.guidance.runtimeWarning");
    case "config_hygiene":
      return readiness.config.status === "pass"
        ? t("settings.readiness.guidance.configPass")
        : t("settings.readiness.guidance.configWarning");
    case "minimax_configuration":
      return readiness.minimax.configured
        ? t("settings.readiness.guidance.minimaxPass")
        : t("settings.readiness.guidance.minimaxWarning");
    case "admin_permission":
      return readiness.admin.is_admin
        ? t("settings.readiness.guidance.adminPass")
        : t("settings.readiness.guidance.adminWarning");
    case "real_ssd_handoff_evidence":
      return t("settings.readiness.guidance.ssdAction");
    case "operator_workflow_next":
      return t("settings.readiness.guidance.workflowAction");
    default:
      return item.action;
  }
}
