/**
 * 4-locale i18n slice for Pillars 1 & 2 (Direct Local Git Binding, CEO Sprint Board, Merge Queue).
 *
 * Keeps 100% key and `{placeholder}` parity across `en`, `es`, `fr`, and `ar`
 * without editing `app/lib/i18n-catalogs/*` directly during parallel authoring.
 */

import { useCallback } from "react";

import { useLocale } from "../../components/locale-provider";
import {
  DEFAULT_LOCALE,
  interpolateMessage,
  resolveSupportedLocale,
  type MessageParams,
  type SupportedLocale,
} from "../i18n-formatters";

export const EN_SPRINT_MESSAGES = {
  "projects.tab.overview": "Portfolio & Continuity",
  "projects.tab.sprints": "CEO Sprint Board",
  "projects.tab.mergeQueue": "Merge Queue (VC)",
  "projects.tab.repoBinding": "Local Git Binding",
  "repoBind.title": "Direct Local Git Repository Binding",
  "repoBind.subtitle":
    "Sync committed Git objects via an isolated bare mirror without mutating your working tree.",
  "repoBind.hostPathLabel": "Local host Git repository path",
  "repoBind.branchLabel": "Tracked branch",
  "repoBind.browseButton": "Browse Folder",
  "repoBind.bindButton": "Bind & Sync Bare Mirror",
  "repoBind.syncButton": "Incremental Fetch & Delta Index",
  "repoBind.bindingBusy": "Syncing mirror...",
  "repoBind.loadFailedTitle":
    "Repository binding could not be loaded",
  "repoBind.loadFailedBody":
    "This project may already be bound to a repository. Reload to check ({reason}).",
  "repoBind.unavailableTitle":
    "Local folders are not available here",
  "repoBind.dirtyBadge": "Dirty working tree untouched (committed HEAD synced)",
  "repoBind.cleanBadge": "Working tree clean",
  "repoBind.lastCommit": "Synced HEAD: {commit}",
  "pushBranch.button": "Push Local Branch",
  "pushBranch.modalTitle": "Push Verified Branch to Bound Local Repo",
  "pushBranch.modalDesc":
    "Pushes a verified factory/* branch to your local repository without altering your checked-out files.",
  "pushBranch.branchInputLabel": "Target factory/* branch name",
  "pushBranch.forceLabel": "Allow updating existing factory/* branch (--force-with-lease semantics)",
  "pushBranch.submitButton": "Push Verified Branch",
  "pushBranch.pushing": "Verifying gates & pushing...",
  "pushBranch.closeButton": "Close",
  "pushBranch.successTitle": "Verified branch pushed: {branch}",
  "sprint.planButton": "Plan Multi-Mission Sprint",
  "sprint.approveSowButton": "Approve Sprint SOW & Launch Wave",
  "sprint.dispatchWaveButton": "Dispatch Next Ready Wave",
  "sprint.refreshButton": "Refresh Board",
  "sprint.emptyTitle": "No multi-mission sprints created for this project yet",
  "sprint.emptyBody":
    "Single-click missions work unchanged. Create an opt-in Sprint when decomposing an Epic into parallel single-specialist worktrees.",
  "sprint.col.backlog": "Backlog",
  "sprint.col.sow_quoted": "SOW Quoted",
  "sprint.col.in_engineering": "In Engineering",
  "sprint.col.cto_review": "CTO Review",
  "sprint.col.merge_queue": "Merge Queue",
  "sprint.col.shipped": "Shipped",
  "sprint.waveBadge": "Wave {wave}",
  "sprint.enqueueMergeButton": "Approve & Enqueue Merge",
  "sprint.plannerTitle": "Plan Multi-Mission Sprint (AGENT-02-CEO + AGENT-01-PM)",
  "sprint.titleLabel": "Sprint title",
  "sprint.epicLabel": "Epic / Backlog breakdown (one deliverable per bullet)",
  "sprint.budgetLabel": "Optional Sprint CFO budget cap (USD)",
  "sprint.langLabel": "Default specialist language",
  "sprint.submitPlan": "Generate Wave Plan & SOW Quote",
  "sprint.cancel": "Cancel",
  "mq.title": "AGENT-07-VC Automated Rebase & Preservation Merge Queue",
  "mq.processNext": "Run Rebase & Verification Gate on Next Item",
  "mq.empty": "No branches waiting in the Merge Queue.",
  "mq.resolveConflict": "Spawn Conflict-Repair Mission",
} as const;

export type SprintMessageKey = keyof typeof EN_SPRINT_MESSAGES;
export type SprintMessageCatalog = Record<SprintMessageKey, string>;

export const ES_SPRINT_MESSAGES: SprintMessageCatalog = {
  "projects.tab.overview": "Portafolio y Continuidad",
  "projects.tab.sprints": "Tablero Sprint CEO",
  "projects.tab.mergeQueue": "Cola de Fusión (VC)",
  "projects.tab.repoBinding": "Vínculo Git Local",
  "repoBind.title": "Vinculación Directa de Repositorio Git Local",
  "repoBind.subtitle":
    "Sincroniza objetos Git confirmados mediante un espejo aislado sin modificar su árbol de trabajo.",
  "repoBind.hostPathLabel": "Ruta local del repositorio Git en el host",
  "repoBind.branchLabel": "Rama rastreada",
  "repoBind.browseButton": "Elegir Carpeta",
  "repoBind.bindButton": "Vincular y Sincronizar Espejo",
  "repoBind.syncButton": "Fetch Incremental e Índice Delta",
  "repoBind.bindingBusy": "Sincronizando espejo...",
  "repoBind.loadFailedTitle":
    "No se pudo cargar la vinculación del repositorio",
  "repoBind.loadFailedBody":
    "Es posible que este proyecto ya esté vinculado a un repositorio. Recargue para comprobarlo ({reason}).",
  "repoBind.unavailableTitle":
    "Las carpetas locales no están disponibles aquí",
  "repoBind.dirtyBadge": "Árbol local con cambios sin tocar (HEAD sincronizado)",
  "repoBind.cleanBadge": "Árbol de trabajo limpio",
  "repoBind.lastCommit": "HEAD sincronizado: {commit}",
  "pushBranch.button": "Publicar Rama Local",
  "pushBranch.modalTitle": "Publicar Rama Verificada en Repositorio Local",
  "pushBranch.modalDesc":
    "Publica una rama factory/* verificada en su repositorio local sin alterar sus archivos activos.",
  "pushBranch.branchInputLabel": "Nombre de rama destino factory/*",
  "pushBranch.forceLabel": "Permitir actualizar rama factory/* existente",
  "pushBranch.submitButton": "Publicar Rama Verificada",
  "pushBranch.pushing": "Verificando compuertas y publicando...",
  "pushBranch.closeButton": "Cerrar",
  "pushBranch.successTitle": "Rama verificada publicada: {branch}",
  "sprint.planButton": "Planificar Sprint Multi-Misión",
  "sprint.approveSowButton": "Aprobar SOW del Sprint y Lanzar Ola",
  "sprint.dispatchWaveButton": "Lanzar Siguiente Ola Lista",
  "sprint.refreshButton": "Actualizar Tablero",
  "sprint.emptyTitle": "Aún no hay sprints multi-misión para este proyecto",
  "sprint.emptyBody":
    "Las misiones individuales funcionan igual. Cree un Sprint opcional para descomponer una Épica en worktrees paralelos.",
  "sprint.col.backlog": "Backlog",
  "sprint.col.sow_quoted": "SOW Cotizado",
  "sprint.col.in_engineering": "En Ingeniería",
  "sprint.col.cto_review": "Revisión CTO",
  "sprint.col.merge_queue": "Cola de Fusión",
  "sprint.col.shipped": "Entregado",
  "sprint.waveBadge": "Ola {wave}",
  "sprint.enqueueMergeButton": "Aprobar y Encolar Fusión",
  "sprint.plannerTitle": "Planificar Sprint Multi-Misión (AGENT-02-CEO + AGENT-01-PM)",
  "sprint.titleLabel": "Título del Sprint",
  "sprint.epicLabel": "Desglose de Épica / Backlog (un entregable por línea)",
  "sprint.budgetLabel": "Tope opcional de presupuesto CFO (USD)",
  "sprint.langLabel": "Lenguaje especialista predeterminado",
  "sprint.submitPlan": "Generar Plan de Olas y Cotización SOW",
  "sprint.cancel": "Cancelar",
  "mq.title": "Cola de Fusión con Rebase y Compuerta de Preservación (AGENT-07-VC)",
  "mq.processNext": "Ejecutar Rebase y Verificación en el Siguiente Elemento",
  "mq.empty": "No hay ramas esperando en la Cola de Fusión.",
  "mq.resolveConflict": "Crear Misión de Reparación de Conflicto",
};

export const FR_SPRINT_MESSAGES: SprintMessageCatalog = {
  "projects.tab.overview": "Portefeuille et Continuité",
  "projects.tab.sprints": "Tableau Sprint PDG",
  "projects.tab.mergeQueue": "File de Fusion (VC)",
  "projects.tab.repoBinding": "Liaison Git Locale",
  "repoBind.title": "Liaison Directe au Dépôt Git Local",
  "repoBind.subtitle":
    "Synchronise les objets Git validés via un miroir nu isolé sans modifier votre arbre de travail.",
  "repoBind.hostPathLabel": "Chemin local du dépôt Git hôte",
  "repoBind.branchLabel": "Branche suivie",
  "repoBind.browseButton": "Parcourir",
  "repoBind.bindButton": "Lier et Synchroniser le Miroir",
  "repoBind.syncButton": "Fetch Incrémental et Index Delta",
  "repoBind.bindingBusy": "Synchronisation du miroir...",
  "repoBind.loadFailedTitle":
    "Impossible de charger la liaison du dépôt",
  "repoBind.loadFailedBody":
    "Ce projet est peut-être déjà lié à un dépôt. Rechargez pour vérifier ({reason}).",
  "repoBind.unavailableTitle":
    "Les dossiers locaux ne sont pas accessibles ici",
  "repoBind.dirtyBadge": "Arbre local modifié intact (HEAD validé synchronisé)",
  "repoBind.cleanBadge": "Arbre de travail propre",
  "repoBind.lastCommit": "HEAD synchronisé : {commit}",
  "pushBranch.button": "Pousser Branche Locale",
  "pushBranch.modalTitle": "Pousser la Branche Vérifiée vers le Dépôt Local",
  "pushBranch.modalDesc":
    "Pousse une branche factory/* vérifiée dans votre dépôt local sans toucher à vos fichiers ouverts.",
  "pushBranch.branchInputLabel": "Nom de la branche cible factory/*",
  "pushBranch.forceLabel": "Autoriser la mise à jour d'une branche factory/* existante",
  "pushBranch.submitButton": "Pousser la Branche Vérifiée",
  "pushBranch.pushing": "Vérification et envoi...",
  "pushBranch.closeButton": "Fermer",
  "pushBranch.successTitle": "Branche vérifiée poussée : {branch}",
  "sprint.planButton": "Planifier un Sprint Multi-Missions",
  "sprint.approveSowButton": "Approuver le SOW et Lancer la Vague",
  "sprint.dispatchWaveButton": "Lancer la Prochaine Vague Prête",
  "sprint.refreshButton": "Actualiser le Tableau",
  "sprint.emptyTitle": "Aucun sprint multi-missions créé pour ce projet",
  "sprint.emptyBody":
    "Les missions simples restent inchangées. Créez un Sprint optionnel pour découper une Épopée en worktrees parallèles.",
  "sprint.col.backlog": "Backlog",
  "sprint.col.sow_quoted": "SOW Chiffré",
  "sprint.col.in_engineering": "En Ingénierie",
  "sprint.col.cto_review": "Revue CTO",
  "sprint.col.merge_queue": "File de Fusion",
  "sprint.col.shipped": "Livré",
  "sprint.waveBadge": "Vague {wave}",
  "sprint.enqueueMergeButton": "Approuver et Mettre en File",
  "sprint.plannerTitle": "Planifier un Sprint Multi-Missions (AGENT-02-CEO + AGENT-01-PM)",
  "sprint.titleLabel": "Titre du Sprint",
  "sprint.epicLabel": "Découpage Épopée / Backlog (un livrable par puce)",
  "sprint.budgetLabel": "Plafond budgétaire CFO optionnel (USD)",
  "sprint.langLabel": "Langage spécialiste par défaut",
  "sprint.submitPlan": "Générer le Plan de Vagues et Devis SOW",
  "sprint.cancel": "Annuler",
  "mq.title": "File de Fusion Automatisée avec Rebase et Préservation (AGENT-07-VC)",
  "mq.processNext": "Exécuter Rebase et Vérification sur l'Élément Suivant",
  "mq.empty": "Aucune branche en attente dans la File de Fusion.",
  "mq.resolveConflict": "Lancer une Mission de Résolution de Conflit",
};

export const AR_SPRINT_MESSAGES: SprintMessageCatalog = {
  "projects.tab.overview": "المحفظة والاستمرارية",
  "projects.tab.sprints": "لوحة سبرنت الرئيس التنفيذي",
  "projects.tab.mergeQueue": "طابور الدمج (VC)",
  "projects.tab.repoBinding": "ربط Git المحلي",
  "repoBind.title": "الربط المباشر بمستودع Git المحلي",
  "repoBind.subtitle":
    "يزامن كائنات Git المعتمدة عبر مرآة معزولة دون تعديل شجرة العمل المحلية لديك.",
  "repoBind.hostPathLabel": "مسار مستودع Git المحلي على الجهاز المضيف",
  "repoBind.branchLabel": "الفرع المتتبَّع",
  "repoBind.browseButton": "استعراض المجلد",
  "repoBind.bindButton": "ربط ومزامنة المرآة",
  "repoBind.syncButton": "جلب تزايدي وفهرسة تفاضلية",
  "repoBind.bindingBusy": "جارٍ مزامنة المرآة...",
  "repoBind.loadFailedTitle":
    "تعذّر تحميل ربط المستودع",
  "repoBind.loadFailedBody":
    "قد يكون هذا المشروع مرتبطًا بمستودع بالفعل. أعد التحميل للتحقق ({reason}).",
  "repoBind.unavailableTitle":
    "المجلدات المحلية غير متاحة هنا",
  "repoBind.dirtyBadge": "شجرة العمل غير المحفوظة لم تُمس (تمت مزامنة HEAD المعتمد)",
  "repoBind.cleanBadge": "شجرة العمل نظيفة",
  "repoBind.lastCommit": "التزام HEAD المتزامن: {commit}",
  "pushBranch.button": "دفع فرع محلي",
  "pushBranch.modalTitle": "دفع الفرع المتحقَّق منه إلى المستودع المحلي",
  "pushBranch.modalDesc":
    "يدفع فرع factory/* متحقَّقاً منه إلى مستودعك المحلي دون تغيير ملفاتك المفتوحة.",
  "pushBranch.branchInputLabel": "اسم الفرع الهدف factory/*",
  "pushBranch.forceLabel": "السماح بتحديث فرع factory/* موجود مسبقاً",
  "pushBranch.submitButton": "دفع الفرع المتحقَّق منه",
  "pushBranch.pushing": "جارٍ التحقق من البوابات والدفع...",
  "pushBranch.closeButton": "إغلاق",
  "pushBranch.successTitle": "تم دفع الفرع المتحقَّق منه: {branch}",
  "sprint.planButton": "تخطيط سبرنت متعدد المهام",
  "sprint.approveSowButton": "اعتماد بيان العمل وإطلاق الموجة",
  "sprint.dispatchWaveButton": "إطلاق الموجة الجاهزة التالية",
  "sprint.refreshButton": "تحديث اللوحة",
  "sprint.emptyTitle": "لم يتم إنشاء أي سبرنت متعدد المهام لهذا المشروع بعد",
  "sprint.emptyBody":
    "تعمل المهام الفردية دون تغيير. أنشئ سبرنت اختيارياً لتقسيم ملحمة برمجية إلى أشجار عمل متوازية.",
  "sprint.col.backlog": "قائمة الانتظار",
  "sprint.col.sow_quoted": "مسعَّر ببيان عمل",
  "sprint.col.in_engineering": "قيد الهندسة",
  "sprint.col.cto_review": "مراجعة المدير التقني",
  "sprint.col.merge_queue": "طابور الدمج",
  "sprint.col.shipped": "تم التسليم",
  "sprint.waveBadge": "الموجة {wave}",
  "sprint.enqueueMergeButton": "اعتماد وإدراج في طابور الدمج",
  "sprint.plannerTitle": "تخطيط سبرنت متعدد المهام (AGENT-02-CEO + AGENT-01-PM)",
  "sprint.titleLabel": "عنوان السبرنت",
  "sprint.epicLabel": "تفصيل الملحمة / المهام (مخرَج واحد لكل سطر)",
  "sprint.budgetLabel": "سقف ميزانية المدير المالي الاختياري (دولار)",
  "sprint.langLabel": "لغة المختص الافتراضية",
  "sprint.submitPlan": "توليد خطة الموجات وتسعير بيان العمل",
  "sprint.cancel": "إلغاء",
  "mq.title": "طابور الدمج الآلي مع إعادة الأساس وبوابة الحفاظ (AGENT-07-VC)",
  "mq.processNext": "تشغيل إعادة الأساس وبوابة التحقق للعنصر التالي",
  "mq.empty": "لا توجد فروع بانتظار الدمج حالياً.",
  "mq.resolveConflict": "إطلاق مهمة إصلاح التعارض",
};

export const SPRINT_LOCALE_CATALOGS: Record<SupportedLocale, SprintMessageCatalog> = {
  en: EN_SPRINT_MESSAGES,
  es: ES_SPRINT_MESSAGES,
  fr: FR_SPRINT_MESSAGES,
  ar: AR_SPRINT_MESSAGES,
};

export function translateSprintMessage(
  key: SprintMessageKey,
  params?: MessageParams,
  locale: SupportedLocale = DEFAULT_LOCALE,
): string {
  const resolved = resolveSupportedLocale(locale);
  const template = SPRINT_LOCALE_CATALOGS[resolved]?.[key] ?? EN_SPRINT_MESSAGES[key];
  return interpolateMessage(template, params);
}

export function useSprintTranslation() {
  const { locale } = useLocale();
  const ts = useCallback(
    (key: SprintMessageKey, params?: MessageParams) =>
      translateSprintMessage(key, params, locale),
    [locale],
  );
  return { locale, ts };
}
