"use client";

import { useCallback } from "react";

import { useLocale } from "../../components/locale-provider";
import type { SupportedLocale } from "../i18n";

export type DeepWikiMemoryKey =
  | "wiki.title"
  | "wiki.subtitle"
  | "wiki.loadButton"
  | "wiki.refreshButton"
  | "wiki.loading"
  | "wiki.localOnlyBadge"
  | "wiki.commitLabel"
  | "wiki.backendLabel"
  | "wiki.revHead"
  | "wiki.revBaseline"
  | "wiki.tabModuleGraph"
  | "wiki.tabDataFlow"
  | "wiki.tabModules"
  | "wiki.tabBusinessRules"
  | "wiki.filterPlaceholder"
  | "wiki.emptyPrompt"
  | "wiki.noRules"
  | "wiki.inspectorTitle"
  | "wiki.closeInspector"
  | "wiki.openInOutput"
  | "mermaid.showSource"
  | "mermaid.hideSource"
  | "mermaid.copySource"
  | "mermaid.copied"
  | "mermaid.emptyGraph"
  | "postmortem.title"
  | "postmortem.subtitle"
  | "postmortem.projectLabel"
  | "postmortem.scanButton"
  | "postmortem.promoteButton"
  | "postmortem.empty"
  | "postmortem.recurrence"
  | "repoRules.title"
  | "repoRules.subtitle"
  | "repoRules.quarantinedWarning"
  | "repoRules.approve"
  | "repoRules.dismiss";

type CatalogSlice = Record<DeepWikiMemoryKey, string>;

export const DEEPWIKI_MEMORY_MESSAGES: Record<SupportedLocale, CatalogSlice> = {
  en: {
    "wiki.title": "Engineering Wiki & Business-Rule Dictionary",
    "wiki.subtitle": "100% local, commit-SHA-pinned module architecture, call graphs, and Pod E legacy business rules.",
    "wiki.loadButton": "Load Local Engineering Wiki",
    "wiki.refreshButton": "Refresh Wiki",
    "wiki.loading": "Synthesizing local symbol graph and business-rule atlas...",
    "wiki.localOnlyBadge": "100% Local · Zero Cloud Egress",
    "wiki.commitLabel": "Pinned Commit",
    "wiki.backendLabel": "Graph Store",
    "wiki.revHead": "HEAD Revision",
    "wiki.revBaseline": "Baseline Revision",
    "wiki.tabModuleGraph": "Module Dependency Diagram",
    "wiki.tabDataFlow": "Business-Rule Data Flow",
    "wiki.tabModules": "Modules ({count})",
    "wiki.tabBusinessRules": "Business Rules ({count})",
    "wiki.filterPlaceholder": "Filter modules, symbols, or business rules...",
    "wiki.emptyPrompt": "Generate the commit-pinned local Engineering Wiki to explore clickable Mermaid architecture diagrams and legacy business rules.",
    "wiki.noRules": "No domain or Pod E legacy business rules matched the current filter.",
    "wiki.inspectorTitle": "Commit-Pinned Source Inspector",
    "wiki.closeInspector": "Close Inspector",
    "wiki.openInOutput": "Open in Code Output",
    "mermaid.showSource": "View Mermaid (.mmd)",
    "mermaid.hideSource": "Hide Mermaid (.mmd)",
    "mermaid.copySource": "Copy Mermaid",
    "mermaid.copied": "Copied .mmd",
    "mermaid.emptyGraph": "No diagram nodes available for this snapshot.",
    "postmortem.title": "AGENT-06-IS Post-Mortem Playbook Candidates",
    "postmortem.subtitle": "Distill recurring RQCA repairs and CTO review lessons into project-scoped draft Knowledge Packs.",
    "postmortem.projectLabel": "Project ID",
    "postmortem.scanButton": "Scan Recurring Lessons",
    "postmortem.promoteButton": "Promote to Draft Playbook",
    "postmortem.empty": "No recurring post-mortem repair clusters found for this project yet.",
    "postmortem.recurrence": "{count} mission(s)",
    "repoRules.title": "Imported Repository Agent Conventions (Pending Approval)",
    "repoRules.subtitle": "Sanitized rules detected in target-repo AGENTS.md / CLAUDE.md / .cursorrules. Inactive until approved.",
    "repoRules.quarantinedWarning": "{count} suspicious directive(s) were quarantined by Prompt Guard.",
    "repoRules.approve": "Approve Rule",
    "repoRules.dismiss": "Dismiss",
  },
  es: {
    "wiki.title": "Wiki de Ingeniería y Diccionario de Reglas de Negocio",
    "wiki.subtitle": "Arquitectura de módulos, grafos de llamadas y reglas heredadas Pod E 100% locales fijadas por commit SHA.",
    "wiki.loadButton": "Cargar Wiki Local de Ingeniería",
    "wiki.refreshButton": "Actualizar Wiki",
    "wiki.loading": "Sintetizando grafo local de símbolos y atlas de reglas...",
    "wiki.localOnlyBadge": "100% Local · Cero Salida a la Nube",
    "wiki.commitLabel": "Commit Fijado",
    "wiki.backendLabel": "Almacén de Grafo",
    "wiki.revHead": "Revisión HEAD",
    "wiki.revBaseline": "Revisión Base",
    "wiki.tabModuleGraph": "Diagrama de Dependencias",
    "wiki.tabDataFlow": "Flujo de Reglas de Negocio",
    "wiki.tabModules": "Módulos ({count})",
    "wiki.tabBusinessRules": "Reglas de Negocio ({count})",
    "wiki.filterPlaceholder": "Filtrar módulos, símbolos o reglas de negocio...",
    "wiki.emptyPrompt": "Genere la Wiki de Ingeniería local fijada por commit para explorar diagramas Mermaid interactivos y reglas heredadas.",
    "wiki.noRules": "Ninguna regla de negocio o legado Pod E coincide con el filtro actual.",
    "wiki.inspectorTitle": "Inspector de Código Fijado por Commit",
    "wiki.closeInspector": "Cerrar Inspector",
    "wiki.openInOutput": "Abrir en Salida de Código",
    "mermaid.showSource": "Ver Mermaid (.mmd)",
    "mermaid.hideSource": "Ocultar Mermaid (.mmd)",
    "mermaid.copySource": "Copiar Mermaid",
    "mermaid.copied": ".mmd Copiado",
    "mermaid.emptyGraph": "No hay nodos de diagrama disponibles para esta instantánea.",
    "postmortem.title": "Candidatos de Playbook Post-Mortem (AGENT-06-IS)",
    "postmortem.subtitle": "Destile reparaciones recurrentes de RQCA y revisiones del CTO en paquetes borrador por proyecto.",
    "postmortem.projectLabel": "ID del Proyecto",
    "postmortem.scanButton": "Escanear Lecciones Recurrentes",
    "postmortem.promoteButton": "Promover a Playbook Borrador",
    "postmortem.empty": "Aún no se encontraron grupos recurrentes de reparación post-mortem para este proyecto.",
    "postmortem.recurrence": "{count} misión(es)",
    "repoRules.title": "Convenciones de Agentes Importadas del Repositorio (Pendientes)",
    "repoRules.subtitle": "Reglas saneadas detectadas en AGENTS.md / CLAUDE.md / .cursorrules. Inactivas hasta su aprobación.",
    "repoRules.quarantinedWarning": "{count} directiva(s) sospechosa(s) fueron puestas en cuarentena por Prompt Guard.",
    "repoRules.approve": "Aprobar Regla",
    "repoRules.dismiss": "Descartar",
  },
  fr: {
    "wiki.title": "Wiki d'Ingénierie et Dictionnaire des Règles Métier",
    "wiki.subtitle": "Architecture modulaire, graphes d'appels et règles héritées Pod E 100% locaux épinglés au commit SHA.",
    "wiki.loadButton": "Charger le Wiki Local d'Ingénierie",
    "wiki.refreshButton": "Actualiser le Wiki",
    "wiki.loading": "Synthèse locale du graphe de symboles et de l'atlas métier...",
    "wiki.localOnlyBadge": "100% Local · Zéro Fuite Cloud",
    "wiki.commitLabel": "Commit Épinglé",
    "wiki.backendLabel": "Moteur de Graphe",
    "wiki.revHead": "Révision HEAD",
    "wiki.revBaseline": "Révision Initiale",
    "wiki.tabModuleGraph": "Diagramme des Modules",
    "wiki.tabDataFlow": "Flux des Règles Métier",
    "wiki.tabModules": "Modules ({count})",
    "wiki.tabBusinessRules": "Règles Métier ({count})",
    "wiki.filterPlaceholder": "Filtrer les modules, symboles ou règles métier...",
    "wiki.emptyPrompt": "Générez le Wiki d'Ingénierie local épinglé au commit pour explorer les diagrammes Mermaid cliquables.",
    "wiki.noRules": "Aucune règle métier ou Pod E ne correspond au filtre actuel.",
    "wiki.inspectorTitle": "Inspecteur de Code Épinglé au Commit",
    "wiki.closeInspector": "Fermer l'Inspecteur",
    "wiki.openInOutput": "Ouvrir dans le Code",
    "mermaid.showSource": "Voir Mermaid (.mmd)",
    "mermaid.hideSource": "Masquer Mermaid (.mmd)",
    "mermaid.copySource": "Copier Mermaid",
    "mermaid.copied": ".mmd Copié",
    "mermaid.emptyGraph": "Aucun nœud de diagramme disponible pour cet instantané.",
    "postmortem.title": "Candidats Playbooks Post-Mortem (AGENT-06-IS)",
    "postmortem.subtitle": "Transformez les réparations RQCA récurrentes et revues CTO en brouillons Knowledge Packs du projet.",
    "postmortem.projectLabel": "ID du Projet",
    "postmortem.scanButton": "Analyser les Leçons Récurrentes",
    "postmortem.promoteButton": "Promouvoir en Brouillon Playbook",
    "postmortem.empty": "Aucun groupe récurrent de réparation post-mortem trouvé pour ce projet.",
    "postmortem.recurrence": "{count} mission(s)",
    "repoRules.title": "Conventions d'Agents Importées du Dépôt (En Attente)",
    "repoRules.subtitle": "Règles nettoyées détectées dans AGENTS.md / CLAUDE.md / .cursorrules. Inactives jusqu'à approbation.",
    "repoRules.quarantinedWarning": "{count} directive(s) suspecte(s) mise(s) en quarantaine par Prompt Guard.",
    "repoRules.approve": "Approuver la Règle",
    "repoRules.dismiss": "Ignorer",
  },
  ar: {
    "wiki.title": "موسوعة الهندسة وقاموس قواعد الأعمال",
    "wiki.subtitle": "بنية الوحدات ومخططات الاستدعاء وقواعد Pod E الموروثة محلياً 100% ومثبتة ببصمة الالتزام.",
    "wiki.loadButton": "تحميل موسوعة الهندسة المحلية",
    "wiki.refreshButton": "تحديث الموسوعة",
    "wiki.loading": "جارٍ تركيب مخطط الرموز المحلي وأطلس قواعد الأعمال...",
    "wiki.localOnlyBadge": "محلي 100% · صفر تسرب سحابي",
    "wiki.commitLabel": "الالتزام المثبت",
    "wiki.backendLabel": "مخزن المخطط",
    "wiki.revHead": "مراجعة HEAD",
    "wiki.revBaseline": "المراجعة الأساسية",
    "wiki.tabModuleGraph": "مخطط اعتماديات الوحدات",
    "wiki.tabDataFlow": "تدفق بيانات قواعد الأعمال",
    "wiki.tabModules": "الوحدات ({count})",
    "wiki.tabBusinessRules": "قواعد الأعمال ({count})",
    "wiki.filterPlaceholder": "تصفية الوحدات أو الرموز أو قواعد الأعمال...",
    "wiki.emptyPrompt": "أنشئ موسوعة الهندسة المحلية المثبتة بالالتزام لاستكشاف مخططات Mermaid التفاعلية وقواعد الأعمال.",
    "wiki.noRules": "لا توجد قواعد أعمال أو قواعد Pod E مطابقة للتصفية الحالية.",
    "wiki.inspectorTitle": "فاحص المصدر المثبت بالالتزام",
    "wiki.closeInspector": "إغلاق الفاحص",
    "wiki.openInOutput": "فتح في مخرجات الكود",
    "mermaid.showSource": "عرض Mermaid (.mmd)",
    "mermaid.hideSource": "إخفاء Mermaid (.mmd)",
    "mermaid.copySource": "نسخ Mermaid",
    "mermaid.copied": "تم نسخ .mmd",
    "mermaid.emptyGraph": "لا توجد عقد مخطط متاحة لهذه اللقطة.",
    "postmortem.title": "مرشحو أدلة ما بعد المراجعة (AGENT-06-IS)",
    "postmortem.subtitle": "استخلاص إصلاحات RQCA المتكررة وملاحظات CTO إلى حزم معرفة مسودة خاصة بالمشروع.",
    "postmortem.projectLabel": "معرّف المشروع",
    "postmortem.scanButton": "فحص الدروس المتكررة",
    "postmortem.promoteButton": "ترقية إلى مسودة دليل",
    "postmortem.empty": "لم يتم العثور على أنماط إصلاح متكررة لهذا المشروع بعد.",
    "postmortem.recurrence": "{count} مهمة",
    "repoRules.title": "قواعد وكلاء المستودع المستوردة (بانتظار الموافقة)",
    "repoRules.subtitle": "قواعد منقّاة تم اكتشافها في AGENTS.md / CLAUDE.md / .cursorrules. غير مفعلة حتى الموافقة.",
    "repoRules.quarantinedWarning": "تم عزل {count} توجيهات مشبوهة بواسطة حارس المحثات.",
    "repoRules.approve": "الموافقة على القاعدة",
    "repoRules.dismiss": "تجاهل",
  },
};

export function tDeepWikiMemory(
  locale: SupportedLocale,
  key: DeepWikiMemoryKey,
  params?: Record<string, string | number>,
): string {
  const catalog = DEEPWIKI_MEMORY_MESSAGES[locale] ?? DEEPWIKI_MEMORY_MESSAGES.en;
  let template = catalog[key] ?? DEEPWIKI_MEMORY_MESSAGES.en[key];
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      template = template.replaceAll(`{${k}}`, String(v));
    }
  }
  return template;
}

export function useDeepWikiMemoryT() {
  const { locale } = useLocale();
  return useCallback(
    (key: DeepWikiMemoryKey, params?: Record<string, string | number>) =>
      tDeepWikiMemory(locale, key, params),
    [locale],
  );
}
