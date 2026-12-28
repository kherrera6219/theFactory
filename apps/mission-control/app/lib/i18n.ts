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
  "locale.betaHint": "Beta: navigation and core controls are localized; technical telemetry remains in English.",
  "missions.eyebrow": "Missions",
  "missions.title": "Mission Intake and Lifecycle",
  "missions.description": "Submit new refinery missions, monitor transition states, and recover safely from runtime interruptions.",
  "missions.launch": "Launch Mission",
  "missions.submitting": "Submitting...",
  "missions.refresh": "Refresh",
  "missions.loadingList": "Loading recent missions...",
  "missions.listUnavailable": "Recent missions are unavailable",
  "missionDetail.eyebrow": "Mission Detail",
  "missionDetail.title": "Mission Detail",
  "missionDetail.backToMissions": "Back to Missions",
  "missionDetail.continueWithPm": "Continue with PM",
  "missionDetail.refresh": "Refresh",
  "missionDetail.refreshing": "Refreshing…",
  "missionDetail.pauseMonitor": "Pause Monitor",
  "missionDetail.resumeMonitor": "Resume Monitor",
  "missionDetail.cancelMission": "Cancel Mission",
  "missionDetail.loading": "Loading mission details...",
  "missionDetail.resolveBlockerCta": "Resolve Blocker in PM Chat →",
  "missionDetail.autoRepairCta": "Auto-Research & Fix Now",
  "missionDetail.dispatchingAgents": "Dispatching Agents…",
  "output.title": "Mission Output",
  "output.back": "← Back",
  "output.acceptCode": "Accept Code",
  "output.accepting": "Accepting...",
  "output.accepted": "✓ Accepted",
  "output.previewApp": "Preview App",
  "output.stopPreview": "Stop Preview",
  "output.startingPreview": "Starting...",
  "output.openFolder": "Open Folder",
  "output.openVsCode": "Open in VS Code",
  "output.copy": "Copy",
  "output.copied": "✓ Copied",
  "output.loading": "Loading output viewer...",
  "output.loadFailed": "Unable to load mission output",
  "output.receiptsTitle": "Requirement Receipts",
  "output.receiptsLoading": "Loading requirement receipts...",
  "output.livePreviewTitle": "Live App Preview",
  "output.reload": "Reload",
  "projects.eyebrow": "Projects",
  "projects.title": "Projects and Templates",
  "projects.description": "Manage active refinery projects, resume paused workstreams, and launch standardized template workflows.",
  "projects.loadingPortfolio": "Building portfolio from mission metadata...",
  "projects.loadingAudit": "Loading project audit trail...",
  "projects.unavailable": "Project portfolio is unavailable",
  "agents.eyebrow": "Agents",
  "agents.title": "Agent Runtime Control Grid",
  "agents.description": "Track the active agent topology, runtime health, and mission workload distribution.",
  "agents.loadingSnapshot": "Loading pod workload summary...",
  "agents.unavailable": "Agent telemetry is unavailable",
  "settings.eyebrow": "Settings",
  "settings.title": "Local Runtime and Integrations",
  "settings.description": "Configure API endpoints, execution limits, and local integration credentials for enterprise operations.",
  "settings.loadingVault": "Loading vault configuration...",
  "settings.integrationsUnavailable": "Unable to load live runtime data",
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
  "locale.betaHint": "Beta: la navegación y los controles principales están traducidos; la telemetría técnica permanece en inglés.",
  "missions.eyebrow": "Misiones",
  "missions.title": "Recepción y ciclo de vida de misiones",
  "missions.description": "Envía nuevas misiones, supervisa los estados de transición y recupérate de forma segura ante interrupciones.",
  "missions.launch": "Lanzar misión",
  "missions.submitting": "Enviando...",
  "missions.refresh": "Actualizar",
  "missions.loadingList": "Cargando misiones recientes...",
  "missions.listUnavailable": "Las misiones recientes no están disponibles",
  "missionDetail.eyebrow": "Detalle de misión",
  "missionDetail.title": "Detalle de misión",
  "missionDetail.backToMissions": "Volver a misiones",
  "missionDetail.continueWithPm": "Continuar con PM",
  "missionDetail.refresh": "Actualizar",
  "missionDetail.refreshing": "Actualizando…",
  "missionDetail.pauseMonitor": "Pausar monitor",
  "missionDetail.resumeMonitor": "Reanudar monitor",
  "missionDetail.cancelMission": "Cancelar misión",
  "missionDetail.loading": "Cargando detalles de la misión...",
  "missionDetail.resolveBlockerCta": "Resolver bloqueo en chat PM →",
  "missionDetail.autoRepairCta": "Investigar y reparar automáticamente",
  "missionDetail.dispatchingAgents": "Despachando agentes…",
  "output.title": "Resultado de misión",
  "output.back": "← Volver",
  "output.acceptCode": "Aceptar código",
  "output.accepting": "Aceptando...",
  "output.accepted": "✓ Aceptado",
  "output.previewApp": "Vista previa",
  "output.stopPreview": "Detener vista previa",
  "output.startingPreview": "Iniciando...",
  "output.openFolder": "Abrir carpeta",
  "output.openVsCode": "Abrir en VS Code",
  "output.copy": "Copiar",
  "output.copied": "✓ Copiado",
  "output.loading": "Cargando visor de resultados...",
  "output.loadFailed": "No se pudo cargar el resultado de la misión",
  "output.receiptsTitle": "Recibos de requisitos",
  "output.receiptsLoading": "Cargando recibos de requisitos...",
  "output.livePreviewTitle": "Vista previa en vivo",
  "output.reload": "Recargar",
  "projects.eyebrow": "Proyectos",
  "projects.title": "Proyectos y plantillas",
  "projects.description": "Administra proyectos activos, reanuda flujos pausados y lanza flujos de plantillas estandarizadas.",
  "projects.loadingPortfolio": "Construyendo portafolio desde metadatos de misiones...",
  "projects.loadingAudit": "Cargando registro de auditoría del proyecto...",
  "projects.unavailable": "El portafolio de proyectos no está disponible",
  "agents.eyebrow": "Agentes",
  "agents.title": "Panel de control de agentes",
  "agents.description": "Supervisa la topología activa de agentes, su salud y la distribución de carga de trabajo.",
  "agents.loadingSnapshot": "Cargando resumen de carga de pods...",
  "agents.unavailable": "La telemetría de agentes no está disponible",
  "settings.eyebrow": "Configuración",
  "settings.title": "Ejecución local e integraciones",
  "settings.description": "Configura puntos de conexión API, límites de ejecución y credenciales locales de integración.",
  "settings.loadingVault": "Cargando configuración del almacén...",
  "settings.integrationsUnavailable": "No se pudieron cargar los datos de ejecución en vivo",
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
  "locale.betaHint": "Bêta : la navigation et les actions principales sont traduites ; la télémétrie technique reste en anglais.",
  "missions.eyebrow": "Missions",
  "missions.title": "Création et cycle de vie des missions",
  "missions.description": "Soumettez de nouvelles missions, suivez les transitions d'état et récupérez en toute sécurité après une interruption.",
  "missions.launch": "Lancer la mission",
  "missions.submitting": "Envoi en cours...",
  "missions.refresh": "Actualiser",
  "missions.loadingList": "Chargement des missions récentes...",
  "missions.listUnavailable": "Les missions récentes sont indisponibles",
  "missionDetail.eyebrow": "Détail de la mission",
  "missionDetail.title": "Détail de la mission",
  "missionDetail.backToMissions": "Retour aux missions",
  "missionDetail.continueWithPm": "Continuer avec le PM",
  "missionDetail.refresh": "Actualiser",
  "missionDetail.refreshing": "Actualisation…",
  "missionDetail.pauseMonitor": "Mettre en pause",
  "missionDetail.resumeMonitor": "Reprendre le suivi",
  "missionDetail.cancelMission": "Annuler la mission",
  "missionDetail.loading": "Chargement des détails de la mission...",
  "missionDetail.resolveBlockerCta": "Résoudre le blocage dans le chat PM →",
  "missionDetail.autoRepairCta": "Rechercher et réparer automatiquement",
  "missionDetail.dispatchingAgents": "Déploiement des agents…",
  "output.title": "Résultat de la mission",
  "output.back": "← Retour",
  "output.acceptCode": "Accepter le code",
  "output.accepting": "Validation...",
  "output.accepted": "✓ Accepté",
  "output.previewApp": "Aperçu de l'application",
  "output.stopPreview": "Arrêter l'aperçu",
  "output.startingPreview": "Démarrage...",
  "output.openFolder": "Ouvrir le dossier",
  "output.openVsCode": "Ouvrir dans VS Code",
  "output.copy": "Copier",
  "output.copied": "✓ Copié",
  "output.loading": "Chargement de la vue de sortie...",
  "output.loadFailed": "Impossible de charger le résultat de la mission",
  "output.receiptsTitle": "Preuves des exigences",
  "output.receiptsLoading": "Chargement des preuves des exigences...",
  "output.livePreviewTitle": "Aperçu en direct",
  "output.reload": "Recharger",
  "projects.eyebrow": "Projets",
  "projects.title": "Projets et modèles",
  "projects.description": "Gérez les projets actifs, reprenez les flux en pause et lancez des modèles standardisés.",
  "projects.loadingPortfolio": "Construction du portefeuille à partir des métadonnées...",
  "projects.loadingAudit": "Chargement du journal d'audit du projet...",
  "projects.unavailable": "Le portefeuille de projets est indisponible",
  "agents.eyebrow": "Agents",
  "agents.title": "Grille de contrôle des agents",
  "agents.description": "Suivez la topologie active des agents, leur état de santé et la répartition de charge.",
  "agents.loadingSnapshot": "Chargement du résumé de charge des pods...",
  "agents.unavailable": "La télémétrie des agents est indisponible",
  "settings.eyebrow": "Paramètres",
  "settings.title": "Exécution locale et intégrations",
  "settings.description": "Configurez les points d'accès API, les limites d'exécution et les identifiants locaux.",
  "settings.loadingVault": "Chargement de la configuration du coffre...",
  "settings.integrationsUnavailable": "Impossible de charger les données d'exécution en direct",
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
  "locale.betaHint": "تجريبي: التنقل وعناصر التحكم الرئيسية مترجمة؛ تبقى القياسات التقنية بالإنجليزية.",
  "missions.eyebrow": "المهام",
  "missions.title": "إدخال المهام ودورة حياتها",
  "missions.description": "أرسل مهام جديدة وراقب حالات الانتقال وتعافَ بأمان من انقطاعات التشغيل.",
  "missions.launch": "إطلاق المهمة",
  "missions.submitting": "جارٍ الإرسال...",
  "missions.refresh": "تحديث",
  "missions.loadingList": "جارٍ تحميل المهام الأخيرة...",
  "missions.listUnavailable": "المهام الأخيرة غير متاحة",
  "missionDetail.eyebrow": "تفاصيل المهمة",
  "missionDetail.title": "تفاصيل المهمة",
  "missionDetail.backToMissions": "العودة إلى المهام",
  "missionDetail.continueWithPm": "المتابعة مع مدير المنتج",
  "missionDetail.refresh": "تحديث",
  "missionDetail.refreshing": "جارٍ التحديث…",
  "missionDetail.pauseMonitor": "إيقاف المراقبة مؤقتًا",
  "missionDetail.resumeMonitor": "استئناف المراقبة",
  "missionDetail.cancelMission": "إلغاء المهمة",
  "missionDetail.loading": "جارٍ تحميل تفاصيل المهمة...",
  "missionDetail.resolveBlockerCta": "حل العائق في محادثة مدير المنتج ←",
  "missionDetail.autoRepairCta": "البحث والإصلاح تلقائيًا الآن",
  "missionDetail.dispatchingAgents": "جارٍ إرسال الوكلاء…",
  "output.title": "مخرجات المهمة",
  "output.back": "→ رجوع",
  "output.acceptCode": "اعتماد الشيفرة",
  "output.accepting": "جارٍ الاعتماد...",
  "output.accepted": "✓ معتمد",
  "output.previewApp": "معاينة التطبيق",
  "output.stopPreview": "إيقاف المعاينة",
  "output.startingPreview": "جارٍ التشغيل...",
  "output.openFolder": "فتح المجلد",
  "output.openVsCode": "فتح في VS Code",
  "output.copy": "نسخ",
  "output.copied": "✓ تم النسخ",
  "output.loading": "جارٍ تحميل عارض المخرجات...",
  "output.loadFailed": "تعذر تحميل مخرجات المهمة",
  "output.receiptsTitle": "إيصالات المتطلبات",
  "output.receiptsLoading": "جارٍ تحميل إيصالات المتطلبات...",
  "output.livePreviewTitle": "معاينة مباشرة للتطبيق",
  "output.reload": "إعادة تحميل",
  "projects.eyebrow": "المشاريع",
  "projects.title": "المشاريع والقوالب",
  "projects.description": "أدر المشاريع النشطة واستأنف مسارات العمل المتوقفة وأطلق قوالب موحدة.",
  "projects.loadingPortfolio": "جارٍ بناء محفظة المشاريع من بيانات المهام...",
  "projects.loadingAudit": "جارٍ تحميل سجل تدقيق المشروع...",
  "projects.unavailable": "محفظة المشاريع غير متاحة",
  "agents.eyebrow": "الوكلاء",
  "agents.title": "شبكة التحكم في تشغيل الوكلاء",
  "agents.description": "تتبّع بنية الوكلاء النشطين وحالة التشغيل وتوزيع أعباء المهام.",
  "agents.loadingSnapshot": "جارٍ تحميل ملخص أحمال الوحدات...",
  "agents.unavailable": "قياسات الوكلاء غير متاحة",
  "settings.eyebrow": "الإعدادات",
  "settings.title": "التشغيل المحلي والتكاملات",
  "settings.description": "اضبط نقاط اتصال الواجهة البرمجية وحدود التنفيذ وبيانات الاعتماد المحلية.",
  "settings.loadingVault": "جارٍ تحميل إعدادات الخزنة...",
  "settings.integrationsUnavailable": "تعذر تحميل بيانات التشغيل المباشر",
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
