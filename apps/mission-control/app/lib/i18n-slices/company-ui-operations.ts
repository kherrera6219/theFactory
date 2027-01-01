/** Night Shift and decision inbox text. See `company-ui.ts`. */

import type { Translation } from "./company-ui-types";

export const OPERATIONS_MESSAGES: Record<string, Translation> = {
  "CVE & dependency hygiene": {
    es: "Higiene de dependencias y CVE",
    fr: "Hygiène des dépendances et CVE",
    ar: "سلامة الاعتماديات وثغرات CVE",
  },
  "Dependency absorption trial": {
    es: "Prueba de absorción de dependencias",
    fr: "Essai d'absorption de dépendances",
    ar: "تجربة استيعاب الاعتماديات",
  },
  "Security & license scan": {
    es: "Análisis de seguridad y licencias",
    fr: "Analyse de sécurité et de licences",
    ar: "فحص الأمان والتراخيص",
  },
  "Workflow replay regression check": {
    es: "Comprobación de regresiones por repetición de flujos",
    fr: "Contrôle de régression par relecture des parcours",
    ar: "فحص التراجع بإعادة تشغيل مسارات العمل",
  },
  "Open issue reproduction": {
    es: "Reproducción de incidencias abiertas",
    fr: "Reproduction des tickets ouverts",
    ar: "إعادة إنتاج المشكلات المفتوحة",
  },
  "Local Ollama ($0 cloud spend)": {
    es: "Ollama local (sin gasto en la nube)",
    fr: "Ollama local (aucune dépense cloud)",
    ar: "Ollama محلي (بلا إنفاق سحابي)",
  },
  "Tier 4 Economy (low-cost cloud)": {
    es: "Nivel 4 económico (nube de bajo coste)",
    fr: "Niveau 4 économique (cloud à bas coût)",
    ar: "المستوى 4 الاقتصادي (سحابة منخفضة التكلفة)",
  },
  "Tiered Standard (balanced)": {
    es: "Estándar por niveles (equilibrado)",
    fr: "Standard par niveaux (équilibré)",
    ar: "قياسي متعدد المستويات (متوازن)",
  },
  "Night Shift Scheduler is disabled (NIGHTSHIFT_SCHEDULER_ENABLED=false).": {
    es: "El planificador del turno de noche está desactivado (NIGHTSHIFT_SCHEDULER_ENABLED=false).",
    fr: "Le planificateur de l'équipe de nuit est désactivé (NIGHTSHIFT_SCHEDULER_ENABLED=false).",
    ar: "مُجدول النوبة الليلية معطّل (NIGHTSHIFT_SCHEDULER_ENABLED=false).",
  },
  "Unable to load Night Shift policy.": {
    es: "No se pudo cargar la política del turno de noche.",
    fr: "Impossible de charger la politique de l'équipe de nuit.",
    ar: "تعذّر تحميل سياسة النوبة الليلية.",
  },
  "Select or enter a project ID before saving policy.": {
    es: "Seleccione o introduzca un ID de proyecto antes de guardar la política.",
    fr: "Sélectionnez ou saisissez un ID de projet avant d'enregistrer la politique.",
    ar: "اختر معرّف المشروع أو أدخله قبل حفظ السياسة.",
  },
  "Nightly CFO spend cap must be between $0.00 and $500.00.": {
    es: "El límite de gasto por noche debe estar entre $0.00 y $500.00.",
    fr: "Le plafond de dépense par nuit doit être compris entre $0.00 et $500.00.",
    ar: "يجب أن يكون حد الإنفاق الليلي بين $0.00 و$500.00.",
  },
  "Weekly CFO spend cap must be between $0.00 and $2500.00.": {
    es: "El límite de gasto semanal debe estar entre $0.00 y $2500.00.",
    fr: "Le plafond de dépense hebdomadaire doit être compris entre $0.00 et $2500.00.",
    ar: "يجب أن يكون حد الإنفاق الأسبوعي بين $0.00 و$2500.00.",
  },
  "Emergency stop activated for {0}. Scheduled runs are halted.": {
    es: "Parada de emergencia activada para {0}. Las ejecuciones programadas están detenidas.",
    fr: "Arrêt d'urgence activé pour {0}. Les exécutions planifiées sont suspendues.",
    ar: "تم تفعيل الإيقاف الطارئ للمشروع {0}. عمليات التشغيل المجدولة متوقفة.",
  },
  "Saved Night Shift policy for {0}.": {
    es: "Política del turno de noche guardada para {0}.",
    fr: "Politique de l'équipe de nuit enregistrée pour {0}.",
    ar: "تم حفظ سياسة النوبة الليلية للمشروع {0}.",
  },
  "Unable to save Night Shift policy.": {
    es: "No se pudo guardar la política del turno de noche.",
    fr: "Impossible d'enregistrer la politique de l'équipe de nuit.",
    ar: "تعذّر حفظ سياسة النوبة الليلية.",
  },
  "Select or enter a project ID before triggering a dry run.": {
    es: "Seleccione o introduzca un ID de proyecto antes de iniciar una simulación.",
    fr: "Sélectionnez ou saisissez un ID de projet avant de lancer une simulation.",
    ar: "اختر معرّف المشروع أو أدخله قبل بدء تشغيل تجريبي.",
  },
  "Dry-run completed ({0}, {1} proposal(s)).": {
    es: "Simulación terminada ({0}, {1} propuesta(s)).",
    fr: "Simulation terminée ({0}, {1} proposition(s)).",
    ar: "اكتمل التشغيل التجريبي ({0}، {1} من المقترحات).",
  },
  "Dry-run skipped: {0}.": {
    es: "Simulación omitida: {0}.",
    fr: "Simulation ignorée : {0}.",
    ar: "تم تخطي التشغيل التجريبي: {0}.",
  },
  "Unable to trigger Night Shift dry run.": {
    es: "No se pudo iniciar la simulación del turno de noche.",
    fr: "Impossible de lancer la simulation de l'équipe de nuit.",
    ar: "تعذّر بدء التشغيل التجريبي للنوبة الليلية.",
  },
  "Night Shift Scheduler & CFO Policy": {
    es: "Planificador del turno de noche y política de gasto",
    fr: "Planificateur de l'équipe de nuit et politique de dépense",
    ar: "مُجدول النوبة الليلية وسياسة الإنفاق",
  },
  "Configure opt-in overnight read-only maintenance sweeps, CFO spend caps, model routing, emergency stops, and manual dry runs.": {
    es: "Configure revisiones nocturnas opcionales de solo lectura, límites de gasto, selección de modelos, paradas de emergencia y simulaciones manuales.",
    fr: "Configurez les contrôles nocturnes facultatifs en lecture seule, les plafonds de dépense, le choix des modèles, les arrêts d'urgence et les simulations manuelles.",
    ar: "اضبط عمليات الفحص الليلية الاختيارية للقراءة فقط وحدود الإنفاق وتوجيه النماذج والإيقاف الطارئ والتشغيل التجريبي اليدوي.",
  },
  "Emergency Stopped": {
    es: "Parada de emergencia",
    fr: "Arrêt d'urgence",
    ar: "متوقف طارئًا",
  },
  "Schedule Enabled": {
    es: "Programación activada",
    fr: "Planification activée",
    ar: "الجدولة مفعّلة",
  },
  "Paused (Default Off)": {
    es: "En pausa (desactivado por defecto)",
    fr: "En pause (désactivé par défaut)",
    ar: "متوقف مؤقتًا (معطّل افتراضيًا)",
  },
  "Project": {
    es: "Proyecto",
    fr: "Projet",
    ar: "المشروع",
  },
  "Select a project…": {
    es: "Seleccione un proyecto…",
    fr: "Sélectionnez un projet…",
    ar: "اختر مشروعًا…",
  },
  "Project ID": {
    es: "ID de proyecto",
    fr: "ID du projet",
    ar: "معرّف المشروع",
  },
  "Load Policy": {
    es: "Cargar política",
    fr: "Charger la politique",
    ar: "تحميل السياسة",
  },
  "Loading…": {
    es: "Cargando…",
    fr: "Chargement…",
    ar: "جارٍ التحميل…",
  },
  "Load Project Policy": {
    es: "Cargar política del proyecto",
    fr: "Charger la politique du projet",
    ar: "تحميل سياسة المشروع",
  },
  "Night Shift scheduler disabled": {
    es: "Planificador del turno de noche desactivado",
    fr: "Planificateur de l'équipe de nuit désactivé",
    ar: "مُجدول النوبة الليلية معطّل",
  },
  "Set {0} on the orchestrator service and restart the stack to enable scheduled runs and policy mutations.": {
    es: "Configure {0} en el servicio orchestrator y reinicie el sistema para activar las ejecuciones programadas y los cambios de política.",
    fr: "Définissez {0} sur le service orchestrator et redémarrez la pile pour activer les exécutions planifiées et les changements de politique.",
    ar: "عيّن {0} في خدمة orchestrator ثم أعد تشغيل النظام لتفعيل عمليات التشغيل المجدولة وتغييرات السياسة.",
  },
  "Night Shift console error": {
    es: "Error en la consola del turno de noche",
    fr: "Erreur de la console de l'équipe de nuit",
    ar: "خطأ في لوحة النوبة الليلية",
  },
  "Night Shift update": {
    es: "Actualización del turno de noche",
    fr: "Mise à jour de l'équipe de nuit",
    ar: "تحديث النوبة الليلية",
  },
  "Loading Night Shift policy…": {
    es: "Cargando la política del turno de noche…",
    fr: "Chargement de la politique de l'équipe de nuit…",
    ar: "جارٍ تحميل سياسة النوبة الليلية…",
  },
  "Select a project to configure Night Shift": {
    es: "Seleccione un proyecto para configurar el turno de noche",
    fr: "Sélectionnez un projet pour configurer l'équipe de nuit",
    ar: "اختر مشروعًا لضبط النوبة الليلية",
  },
  "Choose a project above or enter a project ID to inspect its CFO spend caps and run a read-only dry run.": {
    es: "Elija un proyecto arriba o introduzca su ID para ver sus límites de gasto y ejecutar una simulación de solo lectura.",
    fr: "Choisissez un projet ci-dessus ou saisissez son ID pour voir ses plafonds de dépense et lancer une simulation en lecture seule.",
    ar: "اختر مشروعًا أعلاه أو أدخل معرّفه لعرض حدود إنفاقه وبدء تشغيل تجريبي للقراءة فقط.",
  },
  "Nightly CFO Spend Cap (USD)": {
    es: "Límite de gasto por noche (USD)",
    fr: "Plafond de dépense par nuit (USD)",
    ar: "حد الإنفاق الليلي (دولار)",
  },
  "Weekly CFO Spend Cap (USD)": {
    es: "Límite de gasto semanal (USD)",
    fr: "Plafond de dépense hebdomadaire (USD)",
    ar: "حد الإنفاق الأسبوعي (دولار)",
  },
  "Routing Mode": {
    es: "Modo de selección de modelos",
    fr: "Mode de choix des modèles",
    ar: "وضع توجيه النماذج",
  },
  "Local Ollama Model": {
    es: "Modelo local de Ollama",
    fr: "Modèle Ollama local",
    ar: "نموذج Ollama المحلي",
  },
  "Schedule (Cron Expression)": {
    es: "Programación (expresión cron)",
    fr: "Planification (expression cron)",
    ar: "الجدول (تعبير cron)",
  },
  "Timezone": {
    es: "Zona horaria",
    fr: "Fuseau horaire",
    ar: "المنطقة الزمنية",
  },
  "Enabled Maintenance Jobs": {
    es: "Tareas de mantenimiento activas",
    fr: "Tâches de maintenance activées",
    ar: "مهام الصيانة المفعّلة",
  },
  "Enable Scheduled Night Shift Runs": {
    es: "Activar las ejecuciones programadas del turno de noche",
    fr: "Activer les exécutions planifiées de l'équipe de nuit",
    ar: "تفعيل عمليات النوبة الليلية المجدولة",
  },
  "Yield when daytime missions are active": {
    es: "Ceder el paso cuando haya misiones activas",
    fr: "Céder la place quand des missions sont actives",
    ar: "التنحّي عند وجود مهام نشطة",
  },
  "Emergency Stop (halt all Night Shift runs)": {
    es: "Parada de emergencia (detener todo el turno de noche)",
    fr: "Arrêt d'urgence (suspendre toute l'équipe de nuit)",
    ar: "إيقاف طارئ (إيقاف جميع عمليات النوبة الليلية)",
  },
  "Note: At least one accepted project version is required before enabling automated overnight scheduling.": {
    es: "Nota: se necesita al menos una versión aceptada del proyecto antes de activar la programación nocturna.",
    fr: "Remarque : au moins une version acceptée du projet est requise avant d'activer la planification nocturne.",
    ar: "ملاحظة: يلزم وجود إصدار مقبول واحد على الأقل من المشروع قبل تفعيل الجدولة الليلية.",
  },
  "Saving…": {
    es: "Guardando…",
    fr: "Enregistrement…",
    ar: "جارٍ الحفظ…",
  },
  "Save Policy": {
    es: "Guardar política",
    fr: "Enregistrer la politique",
    ar: "حفظ السياسة",
  },
  "Running Dry Run…": {
    es: "Ejecutando simulación…",
    fr: "Simulation en cours…",
    ar: "جارٍ التشغيل التجريبي…",
  },
  "Trigger Dry Run": {
    es: "Iniciar simulación",
    fr: "Lancer une simulation",
    ar: "بدء تشغيل تجريبي",
  },
  "Clear Emergency Stop": {
    es: "Quitar la parada de emergencia",
    fr: "Lever l'arrêt d'urgence",
    ar: "إلغاء الإيقاف الطارئ",
  },
  "Emergency Stop Now": {
    es: "Parada de emergencia ahora",
    fr: "Arrêt d'urgence immédiat",
    ar: "إيقاف طارئ الآن",
  },
  "Last Dry-Run Result": {
    es: "Resultado de la última simulación",
    fr: "Résultat de la dernière simulation",
    ar: "نتيجة آخر تشغيل تجريبي",
  },
  "Read-only sweep created {0} proposal(s) · Spend: ${1}": {
    es: "La revisión de solo lectura creó {0} propuesta(s) · Gasto: ${1}",
    fr: "Le contrôle en lecture seule a créé {0} proposition(s) · Dépense : ${1}",
    ar: "أنشأ الفحص للقراءة فقط {0} من المقترحات · الإنفاق: ${1}",
  },
  "No sweep ran (reason: {0}).": {
    es: "No se ejecutó ninguna revisión (motivo: {0}).",
    fr: "Aucun contrôle exécuté (raison : {0}).",
    ar: "لم يُجرَ أي فحص (السبب: {0}).",
  },
  "Unable to load Executive Decision Inbox.": {
    es: "No se pudo cargar la bandeja de decisiones.",
    fr: "Impossible de charger la boîte de décisions.",
    ar: "تعذّر تحميل صندوق القرارات.",
  },
  "Spend cap must be a valid USD amount between $0.05 and $250.00.": {
    es: "El límite de gasto debe ser un importe válido entre $0.05 y $250.00.",
    fr: "Le plafond de dépense doit être un montant valide entre $0.05 et $250.00.",
    ar: "يجب أن يكون حد الإنفاق مبلغًا صالحًا بين $0.05 و$250.00.",
  },
  "Failed to approve proposal.": {
    es: "No se pudo aprobar la propuesta.",
    fr: "Échec de l'approbation de la proposition.",
    ar: "تعذّرت الموافقة على المقترح.",
  },
  "Failed to update proposal.": {
    es: "No se pudo actualizar la propuesta.",
    fr: "Échec de la mise à jour de la proposition.",
    ar: "تعذّر تحديث المقترح.",
  },
  "Loading overnight proposals…": {
    es: "Cargando las propuestas de la noche…",
    fr: "Chargement des propositions de la nuit…",
    ar: "جارٍ تحميل مقترحات الليلة…",
  },
  "Decision Inbox unavailable": {
    es: "Bandeja de decisiones no disponible",
    fr: "Boîte de décisions indisponible",
    ar: "صندوق القرارات غير متاح",
  },
  "Agent": {
    es: "Agente",
    fr: "Agent",
    ar: "الوكيل",
  },
  "Observed": {
    es: "Observado",
    fr: "Observé",
    ar: "وقت الرصد",
  },
  "Confirm Billable Fix Mission (Est. ${0})": {
    es: "Confirmar misión de corrección con coste (est. ${0})",
    fr: "Confirmer la mission corrective payante (est. ${0})",
    ar: "تأكيد مهمة إصلاح مدفوعة (تقدير ${0})",
  },
  "Spend Cap (USD)": {
    es: "Límite de gasto (USD)",
    fr: "Plafond de dépense (USD)",
    ar: "حد الإنفاق (دولار)",
  },
  "Operator Note (optional)": {
    es: "Nota del operador (opcional)",
    fr: "Note de l'opérateur (facultatif)",
    ar: "ملاحظة المشغّل (اختياري)",
  },
  "Optional guidance for the fix mission…": {
    es: "Indicaciones opcionales para la misión de corrección…",
    fr: "Consignes facultatives pour la mission corrective…",
    ar: "إرشادات اختيارية لمهمة الإصلاح…",
  },
  "Confirm & Launch Fix Mission": {
    es: "Confirmar e iniciar la corrección",
    fr: "Confirmer et lancer la correction",
    ar: "تأكيد وبدء مهمة الإصلاح",
  },
  "Cancel": {
    es: "Cancelar",
    fr: "Annuler",
    ar: "إلغاء",
  },
  "Action failed": {
    es: "La acción falló",
    fr: "Échec de l'action",
    ar: "فشل الإجراء",
  },
};
