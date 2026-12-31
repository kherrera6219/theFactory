import { useCallback } from "react";

import { useLocale } from "../../components/locale-provider";
import type { SupportedLocale } from "../i18n";

export const NIGHTSHIFT_RUNTIME_MESSAGES = {
  en: {
    "inbox.title": "Executive Decision Inbox (Night Shift)",
    "inbox.description":
      "Read-only overnight findings and verified sandbox trials under CFO budget caps. Human CTO approval is required before any branch or mission runs.",
    "inbox.cfoSpend": "CFO Spend: ${spent24h} / ${capNightly} (24h) · ${spent7d} / ${capWeekly} (7d)",
    "inbox.readOnlyBadge": "Read-Only Proposals",
    "inbox.empty": "No overnight proposals awaiting CTO review.",
    "inbox.approve": "Approve & Launch Fix (${cost} est.)",
    "inbox.approving": "Launching…",
    "inbox.snooze": "Snooze",
    "inbox.dismissConfirmTitle":
      "Dismiss this finding for good?",
    "inbox.dismissConfirmBody":
      "Night Shift will not report this finding again for the project. To be reminded later, use Snooze instead.",
    "inbox.degraded":
      "These totals could not be read from the database, so they may be wrong. Reload to try again.",
    "inbox.dismiss": "Dismiss",
    "inbox.viewEvidence": "Inspect trial diff & evidence",
    "inbox.missionLaunched": "Launched fix mission {missionId}",
    "inbox.openAlertsTab": "Open full Decision Inbox",
    "alerts.tabIncidents": "Operational Incidents",
    "alerts.tabDecisionInbox": "Executive Decision Inbox ({count})",
    "alerts.filterPending": "Pending CTO",
    "alerts.filterApproved": "Approved",
    "alerts.filterSnoozed": "Snoozed",
    "alerts.filterDismissed": "Dismissed",
    "alerts.filterAll": "All",
    "databases.companyLiteTitle": "Company-Lite Footprint Active (~2.7 GB Idle RAM)",
    "databases.companyLiteBody":
      "PostgreSQL, PgBouncer, Redis, and Qdrant are active with full hybrid semantic search. Milvus, Neo4j, and SeaweedFS are intentionally sleeping while preserving their volumes; oversized artifacts use the verified local .artifact-store fallback.",
    "runtime.panelTitle": "1b. Container Engine & Footprint Profile",
    "runtime.panelDesc":
      "Opt into Company-Lite to save ~2.6 GB RAM on laptops, or select the Embedded WSL 2 Engine when Docker Desktop is absent.",
    "runtime.engineLabel": "Container runtime backend",
    "runtime.engineExternal": "External Docker Desktop (Default)",
    "runtime.engineEmbedded": "Embedded WSL 2 Engine (Moby — No Docker Desktop)",
    "runtime.engineEmbeddedUnavailable":
      "This installation does not include the embedded engine, so Docker Desktop is required.",
    "runtime.profileLabel": "Database footprint profile",
    "runtime.profileFull": "Enterprise Full Stack (All 6 Databases · ~5.4 GB idle RAM)",
    "runtime.profileLite": "Company-Lite (Postgres + Redis + Qdrant + Local FS · ~2.7 GB idle RAM)",
    "runtime.savedNotice":
      "Saved runtime preference ({engine} / {profile}). Restart the factory stack from the system tray to apply.",
    "runtime.cliHint":
      "CLI topology switch: python scripts/manage_topology.py --mode company-lite (or --mode condensed to restore all 6 databases).",
  },
  es: {
    "inbox.title": "Bandeja Ejecutiva de Decisiones (Turno Nocturno)",
    "inbox.description":
      "Hallazgos nocturnos de solo lectura y pruebas verificadas bajo límites CFO. Se requiere aprobación del CTO antes de ejecutar cualquier misión.",
    "inbox.cfoSpend": "Gasto CFO: ${spent24h} / ${capNightly} (24h) · ${spent7d} / ${capWeekly} (7d)",
    "inbox.readOnlyBadge": "Propuestas de solo lectura",
    "inbox.empty": "No hay propuestas nocturnas pendientes de revisión del CTO.",
    "inbox.approve": "Aprobar y lanzar corrección (${cost} est.)",
    "inbox.approving": "Lanzando…",
    "inbox.snooze": "Posponer",
    "inbox.dismissConfirmTitle":
      "¿Descartar este hallazgo definitivamente?",
    "inbox.dismissConfirmBody":
      "El Turno Nocturno no volverá a informar de este hallazgo en el proyecto. Para verlo más adelante, use Posponer.",
    "inbox.degraded":
      "No se pudieron leer estos totales de la base de datos, por lo que pueden ser incorrectos. Recargue para reintentar.",
    "inbox.dismiss": "Descartar",
    "inbox.viewEvidence": "Inspeccionar diff y evidencia",
    "inbox.missionLaunched": "Misión de corrección lanzada {missionId}",
    "inbox.openAlertsTab": "Abrir Bandeja de Decisiones completa",
    "alerts.tabIncidents": "Incidentes Operativos",
    "alerts.tabDecisionInbox": "Bandeja Ejecutiva ({count})",
    "alerts.filterPending": "Pendientes CTO",
    "alerts.filterApproved": "Aprobadas",
    "alerts.filterSnoozed": "Pospuestas",
    "alerts.filterDismissed": "Descartadas",
    "alerts.filterAll": "Todas",
    "databases.companyLiteTitle": "Perfil Company-Lite Activo (~2.7 GB RAM en reposo)",
    "databases.companyLiteBody":
      "PostgreSQL, PgBouncer, Redis y Qdrant están activos con búsqueda semántica híbrida. Milvus, Neo4j y SeaweedFS están en reposo conservando sus volúmenes; los artefactos grandes usan el respaldo local verificado .artifact-store.",
    "runtime.panelTitle": "1b. Motor de Contenedores y Perfil de Memoria",
    "runtime.panelDesc":
      "Active Company-Lite para ahorrar ~2.6 GB de RAM o elija el Motor WSL 2 Integrado sin Docker Desktop.",
    "runtime.engineLabel": "Motor de contenedores",
    "runtime.engineExternal": "Docker Desktop Externo (Predeterminado)",
    "runtime.engineEmbedded": "Motor WSL 2 Integrado (Moby — Sin Docker Desktop)",
    "runtime.engineEmbeddedUnavailable":
      "Esta instalación no incluye el motor integrado, por lo que se necesita Docker Desktop.",
    "runtime.profileLabel": "Perfil de bases de datos",
    "runtime.profileFull": "Pila Empresarial Completa (6 Bases de Datos · ~5.4 GB RAM)",
    "runtime.profileLite": "Company-Lite (Postgres + Redis + Qdrant + FS Local · ~2.7 GB RAM)",
    "runtime.savedNotice":
      "Preferencia guardada ({engine} / {profile}). Reinicie la fábrica desde la bandeja del sistema para aplicar.",
    "runtime.cliHint":
      "Cambio por CLI: python scripts/manage_topology.py --mode company-lite (o --mode condensed para restaurar las 6 bases de datos).",
  },
  fr: {
    "inbox.title": "Boîte de Décision Exécutive (Équipe de Nuit)",
    "inbox.description":
      "Analyses nocturnes en lecture seule sous plafond budgétaire CFO. L'approbation humaine du CTO est requise avant toute mission.",
    "inbox.cfoSpend": "Dépenses CFO : ${spent24h} / ${capNightly} (24h) · ${spent7d} / ${capWeekly} (7j)",
    "inbox.readOnlyBadge": "Propositions en lecture seule",
    "inbox.empty": "Aucune proposition nocturne en attente du CTO.",
    "inbox.approve": "Approuver et lancer le correctif (${cost} est.)",
    "inbox.approving": "Lancement…",
    "inbox.snooze": "Reporter",
    "inbox.dismissConfirmTitle":
      "Ignorer définitivement ce constat ?",
    "inbox.dismissConfirmBody":
      "L'équipe de nuit ne signalera plus ce constat pour ce projet. Pour le revoir plus tard, utilisez plutôt Reporter.",
    "inbox.degraded":
      "Ces totaux n'ont pas pu être lus dans la base de données et peuvent être faux. Rechargez pour réessayer.",
    "inbox.dismiss": "Ignorer",
    "inbox.viewEvidence": "Inspecter le diff et les preuves",
    "inbox.missionLaunched": "Mission corrective lancée {missionId}",
    "inbox.openAlertsTab": "Ouvrir la Boîte de Décision complète",
    "alerts.tabIncidents": "Incidents Opérationnels",
    "alerts.tabDecisionInbox": "Boîte de Décision ({count})",
    "alerts.filterPending": "En attente CTO",
    "alerts.filterApproved": "Approuvées",
    "alerts.filterSnoozed": "Reportées",
    "alerts.filterDismissed": "Ignorées",
    "alerts.filterAll": "Toutes",
    "databases.companyLiteTitle": "Profil Company-Lite Actif (~2.7 Go RAM au repos)",
    "databases.companyLiteBody":
      "PostgreSQL, PgBouncer, Redis et Qdrant sont actifs. Milvus, Neo4j et SeaweedFS sont en veille avec conservation des volumes ; les gros artefacts utilisent le stockage local vérifié .artifact-store.",
    "runtime.panelTitle": "1b. Moteur de Conteneurs et Profil d'Empreinte",
    "runtime.panelDesc":
      "Activez Company-Lite pour économiser ~2.6 Go de RAM, ou choisissez le moteur WSL 2 intégré sans Docker Desktop.",
    "runtime.engineLabel": "Moteur d'exécution conteneur",
    "runtime.engineExternal": "Docker Desktop Externe (Par défaut)",
    "runtime.engineEmbedded": "Moteur WSL 2 Intégré (Moby — Sans Docker Desktop)",
    "runtime.engineEmbeddedUnavailable":
      "Cette installation n'inclut pas le moteur intégré : Docker Desktop est nécessaire.",
    "runtime.profileLabel": "Profil de bases de données",
    "runtime.profileFull": "Pile Entreprise Complète (6 Bases de données · ~5.4 Go RAM)",
    "runtime.profileLite": "Company-Lite (Postgres + Redis + Qdrant + FS Local · ~2.7 Go RAM)",
    "runtime.savedNotice":
      "Préférence enregistrée ({engine} / {profile}). Redémarrez l'usine depuis la barre système pour appliquer.",
    "runtime.cliHint":
      "Bascule CLI : python scripts/manage_topology.py --mode company-lite (ou --mode condensed pour restaurer les 6 bases).",
  },
  ar: {
    "inbox.title": "صندوق القرارات التنفيذية (المناوبة الليلية)",
    "inbox.description":
      "نتائج فحص ليلية للقراءة فقط ضمن سقف ميزانية المدير المالي. يلزم اعتماد المدير التقني البشري قبل إطلاق أي مهمة.",
    "inbox.cfoSpend": "إنفاق الميزانية: ${spent24h} / ${capNightly} (24س) · ${spent7d} / ${capWeekly} (7أيام)",
    "inbox.readOnlyBadge": "مقترحات للقراءة فقط",
    "inbox.empty": "لا توجد مقترحات ليلية بانتظار مراجعة المدير التقني.",
    "inbox.approve": "اعتماد وإطلاق مهمة الإصلاح (${cost} تقديري)",
    "inbox.approving": "جارٍ الإطلاق…",
    "inbox.snooze": "تأجيل",
    "inbox.dismissConfirmTitle":
      "هل تريد تجاهل هذه النتيجة نهائيًا؟",
    "inbox.dismissConfirmBody":
      "لن تُبلغ المناوبة الليلية عن هذه النتيجة مجددًا في هذا المشروع. لرؤيتها لاحقًا استخدم التأجيل.",
    "inbox.degraded":
      "تعذّرت قراءة هذه المجاميع من قاعدة البيانات، لذا قد تكون غير صحيحة. أعد التحميل للمحاولة مجددًا.",
    "inbox.dismiss": "تجاهل",
    "inbox.viewEvidence": "فحص الفروقات والأدلة",
    "inbox.missionLaunched": "تم إطلاق مهمة الإصلاح {missionId}",
    "inbox.openAlertsTab": "فتح صندوق القرارات الكامل",
    "alerts.tabIncidents": "الحوادث التشغيلية",
    "alerts.tabDecisionInbox": "صندوق القرارات التنفيذية ({count})",
    "alerts.filterPending": "بانتظار الاعتماد",
    "alerts.filterApproved": "معتمدة",
    "alerts.filterSnoozed": "مؤجلة",
    "alerts.filterDismissed": "متجاهلة",
    "alerts.filterAll": "الكل",
    "databases.companyLiteTitle": "وضع Company-Lite نشط (~2.7 غيغابايت ذاكرة خاملة)",
    "databases.companyLiteBody":
      "قواعد PostgreSQL وPgBouncer وRedis وQdrant نشطة بالكامل. تم إسبات Milvus وNeo4j وSeaweedFS مع حفظ البيانات، وتُحفظ المخرجات الكبيرة في مخزن الملفات المحلي المتحقَّق منه .artifact-store.",
    "runtime.panelTitle": "1ب. محرك الحاويات وملف استهلاك الذاكرة",
    "runtime.panelDesc":
      "اختر Company-Lite لتوفير ~2.6 غيغابايت من الذاكرة، أو المحرك المدمج WSL 2 دون الحاجة إلى Docker Desktop.",
    "runtime.engineLabel": "محرك تشغيل الحاويات",
    "runtime.engineExternal": "Docker Desktop خارجي (افتراضي)",
    "runtime.engineEmbedded": "محرك WSL 2 مدمج (Moby — بدون Docker Desktop)",
    "runtime.engineEmbeddedUnavailable":
      "لا يتضمن هذا التثبيت المحرك المدمج، لذا يلزم Docker Desktop.",
    "runtime.profileLabel": "ملف قواعد البيانات",
    "runtime.profileFull": "الحزمة المؤسسية الكاملة (6 قواعد بيانات · ~5.4 غيغابايت)",
    "runtime.profileLite": "Company-Lite (Postgres + Redis + Qdrant + تخزين محلي · ~2.7 غيغابايت)",
    "runtime.savedNotice":
      "تم حفظ الإعداد ({engine} / {profile}). أعد تشغيل المصنع من شريط النظام للتطبيق.",
    "runtime.cliHint":
      "التبديل عبر الطرفية: python scripts/manage_topology.py --mode company-lite (أو --mode condensed لاستعادة القواعد الست).",
  },
} as const;

export type NightshiftMessageKey = keyof (typeof NIGHTSHIFT_RUNTIME_MESSAGES)["en"];

export function translateNightshift(
  locale: SupportedLocale | undefined,
  key: NightshiftMessageKey,
  params?: Record<string, string | number>,
): string {
  const catalog = (locale ? NIGHTSHIFT_RUNTIME_MESSAGES[locale] : undefined) ?? NIGHTSHIFT_RUNTIME_MESSAGES.en;
  const template: string = catalog[key] ?? NIGHTSHIFT_RUNTIME_MESSAGES.en[key];
  if (!params) return template;
  return template.replace(/\{([A-Za-z0-9_]+)\}/g, (_, token: string) =>
    Object.prototype.hasOwnProperty.call(params, token) ? String(params[token]) : `{${token}}`,
  );
}

export function useNightshiftI18n() {
  const { locale } = useLocale();
  const tn = useCallback(
    (key: NightshiftMessageKey, params?: Record<string, string | number>) =>
      translateNightshift(locale, key, params),
    [locale],
  );
  return { locale, tn };
}
