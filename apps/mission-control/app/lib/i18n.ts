/**
 * Lightweight typed i18n/l10n foundation for Mission Control.
 *
 * Uses native `Intl.*` formatters and a strictly typed English base catalog
 * with 100% key parity across supported locales (`en`, `es`, `fr`, `ar`)
 * and automatic fallback to `DEFAULT_LOCALE`.
 */

export const SUPPORTED_LOCALES = ["en", "es", "fr", "ar"] as const;
export type SupportedLocale = (typeof SUPPORTED_LOCALES)[number];
export const DEFAULT_LOCALE: SupportedLocale = "en";

export const LOCALE_LABELS: Record<SupportedLocale, string> = {
  en: "English",
  es: "Español",
  fr: "Français",
  ar: "العربية",
};

const RTL_LANG_CODES = new Set(["ar", "he", "fa", "ur"]);

const EN_MESSAGES = {
  "app.title": "theFactory Mission Control",
  "locale.label": "Language",
  "brand.eyebrow": "HolyGrail",
  "brand.title": "Mission Control",
  "brand.subtitle": "Enterprise local operator console",
  "common.retry": "Retry",
  "common.cancel": "Cancel",
  "common.close": "Close",
  "common.loading": "Loading…",
  "common.search": "Search…",
  "nav.primary": "Primary",
  "nav.group.workflow": "Workflow",
  "nav.group.observability": "Observability",
  "nav.group.configuration": "Configuration",
  "nav.home": "Home",
  "nav.home.desc": "Launch pad and system health",
  "nav.chat": "Chat",
  "nav.chat.desc": "PM Agent conversation and mission intake",
  "nav.missions": "Missions",
  "nav.missions.desc": "Mission lifecycle control center",
  "nav.projects": "Projects",
  "nav.projects.desc": "Operations projects and audit trail",
  "nav.missionHistory": "Mission History",
  "nav.missionHistory.desc": "Full archive under mission operations",
  "nav.agents": "Agents",
  "nav.agents.desc": "Agent and pod monitoring",
  "nav.protocolBus": "Protocol Bus",
  "nav.protocolBus.desc": "Live protocol stream and filters",
  "nav.alerts": "Alerts",
  "nav.alerts.desc": "System alerts and health events",
  "nav.performance": "Performance",
  "nav.performance.desc": "Mission throughput and latency metrics",
  "nav.databases": "Databases",
  "nav.databases.desc": "Database health and diagnostics",
  "nav.repoImport": "Repo Import",
  "nav.repoImport.desc": "Local ZIP import and mission scoping",
  "nav.auditLog": "Audit Log",
  "nav.auditLog.desc": "Chronological system activity and event log",
  "nav.settings": "Settings",
  "nav.settings.desc": "Local runtime and integration controls",
  "error.panelTitle": "Panel Error",
  "error.panelDetail": "An error occurred while loading this panel. Detail: {detail}",
  "error.unknown": "Unknown error",
  "error.workspaceTitle": "Workspace Error",
  "error.whatHappened": "What happened:",
  "error.whatYouCanDo": "What you can do:",
  "error.errorCode": "Error code:",
  "error.referenceId": "Reference ID:",
  "error.retryPage": "Retry Page",
  "error.reloadPage": "Reload Page",
  "error.unexpectedWorkspace": "An unexpected error occurred while rendering this page.",
  "loading.workspace": "Loading workspace...",
  "loading.preparing": "Preparing mission control surfaces and operational context.",
  "palette.label": "Command palette",
  "palette.placeholder": "Type to search, or pick a page below…",
  "palette.placeholderSearching": "Search missions, agents, logic nodes…",
  "palette.searchLabel": "Command palette search",
  "palette.clearSearch": "Clear search",
  "palette.results": "Results",
  "palette.empty": "No results for \"{query}\"",
  "palette.triggerTitle": "Open command palette (Ctrl+K)",
  "palette.group.actions": "Actions",
  "palette.group.missions": "Missions",
  "palette.group.agents": "Agents",
  "palette.group.logicNodes": "Logic Nodes",
  "palette.action.shortcuts": "Open Keyboard Shortcuts",
  "palette.action.shortcutsDesc": "See all keyboard shortcuts",
  "palette.action.refresh": "Refresh Page",
  "palette.action.refreshDesc": "Hard reload current view",
  "palette.hint.navigate": "↑↓ Navigate",
  "palette.hint.select": "↵ Select",
  "palette.hint.close": "Esc Close",
  "session.rateLimited": "Too many failed unlock attempts. Please wait {seconds}s and try again.",
} as const;

export type MessageKey = keyof typeof EN_MESSAGES;
type MessageCatalog = Record<MessageKey, string>;

const ES_MESSAGES: MessageCatalog = {
  "app.title": "theFactory Control de Misiones",
  "locale.label": "Idioma",
  "brand.eyebrow": "HolyGrail",
  "brand.title": "Control de Misiones",
  "brand.subtitle": "Consola local empresarial del operador",
  "common.retry": "Reintentar",
  "common.cancel": "Cancelar",
  "common.close": "Cerrar",
  "common.loading": "Cargando…",
  "common.search": "Buscar…",
  "nav.primary": "Principal",
  "nav.group.workflow": "Flujo de trabajo",
  "nav.group.observability": "Observabilidad",
  "nav.group.configuration": "Configuración",
  "nav.home": "Inicio",
  "nav.home.desc": "Plataforma de lanzamiento y estado del sistema",
  "nav.chat": "Chat",
  "nav.chat.desc": "Conversación con el agente PM e inicio de misiones",
  "nav.missions": "Misiones",
  "nav.missions.desc": "Centro de control del ciclo de vida de misiones",
  "nav.projects": "Proyectos",
  "nav.projects.desc": "Proyectos de operaciones y registro de auditoría",
  "nav.missionHistory": "Historial de misiones",
  "nav.missionHistory.desc": "Archivo completo de operaciones de misiones",
  "nav.agents": "Agentes",
  "nav.agents.desc": "Supervisión de agentes y pods",
  "nav.protocolBus": "Bus de protocolos",
  "nav.protocolBus.desc": "Flujo de protocolos en vivo y filtros",
  "nav.alerts": "Alertas",
  "nav.alerts.desc": "Alertas del sistema y eventos de salud",
  "nav.performance": "Rendimiento",
  "nav.performance.desc": "Métricas de rendimiento y latencia de misiones",
  "nav.databases": "Bases de datos",
  "nav.databases.desc": "Estado y diagnóstico de bases de datos",
  "nav.repoImport": "Importar repositorio",
  "nav.repoImport.desc": "Importación local de ZIP y alcance de misiones",
  "nav.auditLog": "Registro de auditoría",
  "nav.auditLog.desc": "Actividad cronológica y registro de eventos del sistema",
  "nav.settings": "Configuración",
  "nav.settings.desc": "Controles locales de ejecución e integraciones",
  "error.panelTitle": "Error del panel",
  "error.panelDetail": "Ocurrió un error al cargar este panel. Detalle: {detail}",
  "error.unknown": "Error desconocido",
  "error.workspaceTitle": "Error del espacio de trabajo",
  "error.whatHappened": "Qué ocurrió:",
  "error.whatYouCanDo": "Qué puedes hacer:",
  "error.errorCode": "Código de error:",
  "error.referenceId": "ID de referencia:",
  "error.retryPage": "Reintentar página",
  "error.reloadPage": "Recargar página",
  "error.unexpectedWorkspace": "Ocurrió un error inesperado al renderizar esta página.",
  "loading.workspace": "Cargando espacio de trabajo...",
  "loading.preparing": "Preparando las superficies de control y el contexto operativo.",
  "palette.label": "Paleta de comandos",
  "palette.placeholder": "Escribe para buscar o elige una página abajo…",
  "palette.placeholderSearching": "Buscar misiones, agentes, nodos lógicos…",
  "palette.searchLabel": "Búsqueda en la paleta de comandos",
  "palette.clearSearch": "Limpiar búsqueda",
  "palette.results": "Resultados",
  "palette.empty": "Sin resultados para \"{query}\"",
  "palette.triggerTitle": "Abrir paleta de comandos (Ctrl+K)",
  "palette.group.actions": "Acciones",
  "palette.group.missions": "Misiones",
  "palette.group.agents": "Agentes",
  "palette.group.logicNodes": "Nodos lógicos",
  "palette.action.shortcuts": "Abrir atajos de teclado",
  "palette.action.shortcutsDesc": "Ver todos los atajos de teclado",
  "palette.action.refresh": "Actualizar página",
  "palette.action.refreshDesc": "Recarga completa de la vista actual",
  "palette.hint.navigate": "↑↓ Navegar",
  "palette.hint.select": "↵ Seleccionar",
  "palette.hint.close": "Esc Cerrar",
  "session.rateLimited": "Demasiados intentos de desbloqueo fallidos. Espera {seconds}s e inténtalo de nuevo.",
};

const FR_MESSAGES: MessageCatalog = {
  "app.title": "theFactory Centre de Missions",
  "locale.label": "Langue",
  "brand.eyebrow": "HolyGrail",
  "brand.title": "Centre de Missions",
  "brand.subtitle": "Console opérateur locale d'entreprise",
  "common.retry": "Réessayer",
  "common.cancel": "Annuler",
  "common.close": "Fermer",
  "common.loading": "Chargement…",
  "common.search": "Rechercher…",
  "nav.primary": "Navigation principale",
  "nav.group.workflow": "Flux de travail",
  "nav.group.observability": "Observabilité",
  "nav.group.configuration": "Configuration",
  "nav.home": "Accueil",
  "nav.home.desc": "Tableau de lancement et état du système",
  "nav.chat": "Discussion",
  "nav.chat.desc": "Conversation avec l'agent PM et lancement de missions",
  "nav.missions": "Missions",
  "nav.missions.desc": "Centre de contrôle du cycle de vie des missions",
  "nav.projects": "Projets",
  "nav.projects.desc": "Projets opérationnels et piste d'audit",
  "nav.missionHistory": "Historique des missions",
  "nav.missionHistory.desc": "Archive complète des opérations de mission",
  "nav.agents": "Agents",
  "nav.agents.desc": "Surveillance des agents et des pods",
  "nav.protocolBus": "Bus de protocole",
  "nav.protocolBus.desc": "Flux de protocole en direct et filtres",
  "nav.alerts": "Alertes",
  "nav.alerts.desc": "Alertes système et événements de santé",
  "nav.performance": "Performances",
  "nav.performance.desc": "Métriques de débit et de latence des missions",
  "nav.databases": "Bases de données",
  "nav.databases.desc": "Santé et diagnostics des bases de données",
  "nav.repoImport": "Import de dépôt",
  "nav.repoImport.desc": "Import ZIP local et cadrage de mission",
  "nav.auditLog": "Journal d'audit",
  "nav.auditLog.desc": "Activité chronologique et journal des événements",
  "nav.settings": "Paramètres",
  "nav.settings.desc": "Contrôles d'exécution locaux et intégrations",
  "error.panelTitle": "Erreur du panneau",
  "error.panelDetail": "Une erreur est survenue lors du chargement. Détail : {detail}",
  "error.unknown": "Erreur inconnue",
  "error.workspaceTitle": "Erreur de l'espace de travail",
  "error.whatHappened": "Ce qui s'est passé :",
  "error.whatYouCanDo": "Ce que vous pouvez faire :",
  "error.errorCode": "Code d'erreur :",
  "error.referenceId": "ID de référence :",
  "error.retryPage": "Réessayer la page",
  "error.reloadPage": "Recharger la page",
  "error.unexpectedWorkspace": "Une erreur inattendue est survenue lors de l'affichage de cette page.",
  "loading.workspace": "Chargement de l'espace de travail...",
  "loading.preparing": "Préparation des surfaces de contrôle et du contexte opérationnel.",
  "palette.label": "Palette de commandes",
  "palette.placeholder": "Tapez pour rechercher ou choisissez une page ci-dessous…",
  "palette.placeholderSearching": "Rechercher des missions, agents, nœuds logiques…",
  "palette.searchLabel": "Recherche dans la palette de commandes",
  "palette.clearSearch": "Effacer la recherche",
  "palette.results": "Résultats",
  "palette.empty": "Aucun résultat pour « {query} »",
  "palette.triggerTitle": "Ouvrir la palette de commandes (Ctrl+K)",
  "palette.group.actions": "Actions",
  "palette.group.missions": "Missions",
  "palette.group.agents": "Agents",
  "palette.group.logicNodes": "Nœuds logiques",
  "palette.action.shortcuts": "Ouvrir les raccourcis clavier",
  "palette.action.shortcutsDesc": "Afficher tous les raccourcis clavier",
  "palette.action.refresh": "Actualiser la page",
  "palette.action.refreshDesc": "Rechargement complet de la vue actuelle",
  "palette.hint.navigate": "↑↓ Naviguer",
  "palette.hint.select": "↵ Sélectionner",
  "palette.hint.close": "Esc Fermer",
  "session.rateLimited": "Trop de tentatives de déverrouillage échouées. Veuillez patienter {seconds}s et réessayer.",
};

const AR_MESSAGES: MessageCatalog = {
  "app.title": "لوحة تحكم theFactory",
  "locale.label": "اللغة",
  "brand.eyebrow": "HolyGrail",
  "brand.title": "لوحة التحكم",
  "brand.subtitle": "وحدة تحكم محلية للمشغّل المؤسسي",
  "common.retry": "إعادة المحاولة",
  "common.cancel": "إلغاء",
  "common.close": "إغلاق",
  "common.loading": "جارٍ التحميل…",
  "common.search": "بحث…",
  "nav.primary": "التنقل الرئيسي",
  "nav.group.workflow": "سير العمل",
  "nav.group.observability": "المراقبة",
  "nav.group.configuration": "الإعدادات",
  "nav.home": "الرئيسية",
  "nav.home.desc": "منصة الإطلاق وصحة النظام",
  "nav.chat": "المحادثة",
  "nav.chat.desc": "محادثة مدير المنتج واستقبال المهام",
  "nav.missions": "المهام",
  "nav.missions.desc": "مركز التحكم في دورة حياة المهام",
  "nav.projects": "المشاريع",
  "nav.projects.desc": "مشاريع العمليات وسجل التدقيق",
  "nav.missionHistory": "سجل المهام",
  "nav.missionHistory.desc": "الأرشيف الكامل لعمليات المهام",
  "nav.agents": "الوكلاء",
  "nav.agents.desc": "مراقبة الوكلاء والوحدات",
  "nav.protocolBus": "ناقل البروتوكول",
  "nav.protocolBus.desc": "بث البروتوكول المباشر وعوامل التصفية",
  "nav.alerts": "التنبيهات",
  "nav.alerts.desc": "تنبيهات النظام وأحداث الصحة",
  "nav.performance": "الأداء",
  "nav.performance.desc": "مقاييس الإنتاجية وزمن استجابة المهام",
  "nav.databases": "قواعد البيانات",
  "nav.databases.desc": "صحة قواعد البيانات وتشخيصها",
  "nav.repoImport": "استيراد مستودع",
  "nav.repoImport.desc": "استيراد ملف ZIP محلي وتحديد نطاق المهمة",
  "nav.auditLog": "سجل التدقيق",
  "nav.auditLog.desc": "النشاط الزمني وسجل أحداث النظام",
  "nav.settings": "الإعدادات",
  "nav.settings.desc": "عناصر التحكم المحلية في التشغيل والتكاملات",
  "error.panelTitle": "خطأ في اللوحة",
  "error.panelDetail": "حدث خطأ أثناء تحميل هذه اللوحة. التفاصيل: {detail}",
  "error.unknown": "خطأ غير معروف",
  "error.workspaceTitle": "خطأ في مساحة العمل",
  "error.whatHappened": "ما الذي حدث:",
  "error.whatYouCanDo": "ما يمكنك فعله:",
  "error.errorCode": "رمز الخطأ:",
  "error.referenceId": "معرّف المرجع:",
  "error.retryPage": "إعادة محاولة الصفحة",
  "error.reloadPage": "إعادة تحميل الصفحة",
  "error.unexpectedWorkspace": "حدث خطأ غير متوقع أثناء عرض هذه الصفحة.",
  "loading.workspace": "جارٍ تحميل مساحة العمل...",
  "loading.preparing": "جارٍ تجهيز واجهات التحكم والسياق التشغيلي.",
  "palette.label": "لوحة الأوامر",
  "palette.placeholder": "اكتب للبحث أو اختر صفحة أدناه…",
  "palette.placeholderSearching": "ابحث عن المهام والوكلاء والعقد المنطقية…",
  "palette.searchLabel": "البحث في لوحة الأوامر",
  "palette.clearSearch": "مسح البحث",
  "palette.results": "النتائج",
  "palette.empty": "لا توجد نتائج لـ \"{query}\"",
  "palette.triggerTitle": "فتح لوحة الأوامر (Ctrl+K)",
  "palette.group.actions": "إجراءات",
  "palette.group.missions": "المهام",
  "palette.group.agents": "الوكلاء",
  "palette.group.logicNodes": "العقد المنطقية",
  "palette.action.shortcuts": "فتح اختصارات لوحة المفاتيح",
  "palette.action.shortcutsDesc": "عرض جميع اختصارات لوحة المفاتيح",
  "palette.action.refresh": "تحديث الصفحة",
  "palette.action.refreshDesc": "إعادة تحميل العرض الحالي بالكامل",
  "palette.hint.navigate": "↑↓ تنقل",
  "palette.hint.select": "↵ اختيار",
  "palette.hint.close": "Esc إغلاق",
  "session.rateLimited": "محاولات إلغاء قفل فاشلة كثيرة جدًا. يرجى الانتظار {seconds} ثانية والمحاولة مرة أخرى.",
};

const MESSAGE_CATALOGS: Record<SupportedLocale, MessageCatalog> = {
  en: EN_MESSAGES,
  es: ES_MESSAGES,
  fr: FR_MESSAGES,
  ar: AR_MESSAGES,
};

export type MessageParams = Record<string, string | number>;

function normalizeLocaleTag(locale: string | undefined): string {
  return (locale ?? "").trim().replace(/_/g, "-").toLowerCase();
}

function matchSupportedLocale(locale: string | undefined): SupportedLocale | null {
  const normalized = normalizeLocaleTag(locale);
  if (!normalized) {
    return null;
  }
  const exact = SUPPORTED_LOCALES.find((candidate) => candidate === normalized);
  if (exact) {
    return exact;
  }
  const base = normalized.split("-")[0];
  return SUPPORTED_LOCALES.find((candidate) => candidate === base) ?? null;
}

export function getCatalogKeys(): MessageKey[] {
  return Object.keys(EN_MESSAGES) as MessageKey[];
}

export function getCatalogForLocale(
  locale: SupportedLocale,
): Partial<Record<MessageKey, string>> {
  const resolved = resolveSupportedLocale(locale);
  return { ...MESSAGE_CATALOGS[resolved] };
}

export function resolveSupportedLocale(locale?: string): SupportedLocale {
  return matchSupportedLocale(locale) ?? DEFAULT_LOCALE;
}

export function detectPreferredLocale(candidates?: readonly string[]): SupportedLocale {
  const list =
    candidates ??
    (typeof globalThis.navigator !== "undefined"
      ? globalThis.navigator.languages && globalThis.navigator.languages.length > 0
        ? globalThis.navigator.languages
        : globalThis.navigator.language
          ? [globalThis.navigator.language]
          : []
      : []);

  for (const candidate of list) {
    const match = matchSupportedLocale(candidate);
    if (match) {
      return match;
    }
  }
  return DEFAULT_LOCALE;
}

export function isRtlLocale(locale: string): boolean {
  const normalized = normalizeLocaleTag(locale);
  const base = normalized.split("-")[0];
  return RTL_LANG_CODES.has(base);
}

export function getDirection(locale: string): "ltr" | "rtl" {
  return isRtlLocale(locale) ? "rtl" : "ltr";
}

const PSEUDO_CHAR_MAP: Record<string, string> = {
  a: "àà",
  b: "ƀ",
  c: "ç",
  d: "ð",
  e: "ëë",
  f: "ƒ",
  g: "ğ",
  h: "ĥ",
  i: "ïï",
  j: "ĵ",
  k: "ķ",
  l: "ĺ",
  m: "ɱ",
  n: "ñ",
  o: "ôô",
  p: "ƥ",
  q: "ǫ",
  r: "ř",
  s: "š",
  t: "ţ",
  u: "üü",
  v: "ṽ",
  w: "ŵ",
  x: "ẋ",
  y: "ŷ",
  z: "ž",
  A: "ÀÀ",
  B: "Ɓ",
  C: "Ç",
  D: "Ð",
  E: "ËË",
  F: "Ƒ",
  G: "Ğ",
  H: "Ĥ",
  I: "ÏÏ",
  J: "Ĵ",
  K: "Ķ",
  L: "Ĺ",
  M: "Ṁ",
  N: "Ñ",
  O: "ÔÔ",
  P: "Ƥ",
  Q: "Ǫ",
  R: "Ř",
  S: "Š",
  T: "Ţ",
  U: "ÜÜ",
  V: "Ṽ",
  W: "Ŵ",
  X: "Ẋ",
  Y: "Ŷ",
  Z: "Ž",
};

/**
 * Deterministic pseudo-localization transformer for UI truncation checks.
 * Preserves `{placeholder}` interpolation tokens verbatim and wraps output in `[...]`.
 */
export function toPseudoLocale(text: string): string {
  const parts = text.split(/(\{[a-zA-Z0-9_]+\})/g);
  const transformed = parts
    .map((part) => {
      if (/^\{[a-zA-Z0-9_]+\}$/.test(part)) {
        return part;
      }
      let out = "";
      for (const ch of part) {
        out += PSEUDO_CHAR_MAP[ch] ?? ch;
      }
      return out;
    })
    .join("");
  return `[${transformed}]`;
}

function interpolate(template: string, params?: MessageParams): string {
  if (!params) {
    return template;
  }
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key: string) => {
    if (Object.prototype.hasOwnProperty.call(params, key)) {
      return String(params[key]);
    }
    return match;
  });
}

export function t(
  key: MessageKey,
  params?: MessageParams,
  locale: SupportedLocale = DEFAULT_LOCALE,
): string {
  const resolved = resolveSupportedLocale(locale);
  const template = MESSAGE_CATALOGS[resolved]?.[key] ?? EN_MESSAGES[key];
  return interpolate(template, params);
}

export function formatCurrency(
  amount: number,
  locale: string = DEFAULT_LOCALE,
  currency = "USD",
): string {
  if (!Number.isFinite(amount)) {
    return "—";
  }
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
  }).format(amount);
}

export function formatNumber(
  value: number,
  locale: string = DEFAULT_LOCALE,
  options?: Intl.NumberFormatOptions,
): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return new Intl.NumberFormat(locale, options).format(value);
}

export function formatDateTime(
  value: string | Date,
  locale: string = DEFAULT_LOCALE,
  options: Intl.DateTimeFormatOptions = {
    dateStyle: "medium",
    timeStyle: "short",
  },
): string {
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return "Unknown";
  }
  return new Intl.DateTimeFormat(locale, options).format(parsed);
}
