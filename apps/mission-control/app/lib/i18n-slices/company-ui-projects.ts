/** Sprint, epic, review, preview and runtime text. See `company-ui.ts`. */

import type { Translation } from "./company-ui-types";

export const PROJECT_MESSAGES: Record<string, Translation> = {
  "Unable to load sprint board.": {
    es: "No se pudo cargar el tablero del sprint.",
    fr: "Impossible de charger le tableau du sprint.",
    ar: "تعذّر تحميل لوحة السبرنت.",
  },
  "Unable to load sprints.": {
    es: "No se pudieron cargar los sprints.",
    fr: "Impossible de charger les sprints.",
    ar: "تعذّر تحميل السبرنتات.",
  },
  "Select a project to view its Sprint Board": {
    es: "Seleccione un proyecto para ver su tablero de sprints",
    fr: "Sélectionnez un projet pour voir son tableau de sprints",
    ar: "اختر مشروعًا لعرض لوحة السبرنت",
  },
  "SOW approval failed.": {
    es: "No se pudo aprobar el alcance del trabajo.",
    fr: "Échec de l'approbation du cahier des charges.",
    ar: "تعذّرت الموافقة على نطاق العمل.",
  },
  "Wave dispatch failed.": {
    es: "No se pudo lanzar la tanda.",
    fr: "Échec du lancement de la vague.",
    ar: "تعذّر إطلاق الدفعة.",
  },
  "\"{0}\" is ready to start again with the next wave.": {
    es: "\"{0}\" está listo para empezar de nuevo en la próxima tanda.",
    fr: "« {0} » est prêt à redémarrer avec la prochaine vague.",
    ar: "\"{0}\" جاهز للبدء من جديد مع الدفعة التالية.",
  },
  "Retry failed.": {
    es: "No se pudo reintentar.",
    fr: "Échec de la nouvelle tentative.",
    ar: "فشلت إعادة المحاولة.",
  },
  "Merge Queue enqueue failed.": {
    es: "No se pudo añadir a la cola de fusión.",
    fr: "Échec de l'ajout à la file de fusion.",
    ar: "تعذّرت الإضافة إلى قائمة انتظار الدمج.",
  },
  "Select active sprint": {
    es: "Seleccionar el sprint activo",
    fr: "Sélectionner le sprint actif",
    ar: "اختر السبرنت النشط",
  },
  "Approve with unknown cost": {
    es: "Aprobar con coste desconocido",
    fr: "Approuver avec un coût inconnu",
    ar: "الموافقة بتكلفة غير معروفة",
  },
  "Sprint Board disabled": {
    es: "Tablero de sprints desactivado",
    fr: "Tableau de sprints désactivé",
    ar: "لوحة السبرنت معطّلة",
  },
  "Set {0} on the orchestrator service to enable sprint planning and dispatch.": {
    es: "Configure {0} en el servicio orchestrator para activar la planificación y el lanzamiento de sprints.",
    fr: "Définissez {0} sur le service orchestrator pour activer la planification et le lancement des sprints.",
    ar: "عيّن {0} في خدمة orchestrator لتفعيل تخطيط السبرنتات وإطلاقها.",
  },
  "Sprint Board error": {
    es: "Error en el tablero de sprints",
    fr: "Erreur du tableau de sprints",
    ar: "خطأ في لوحة السبرنت",
  },
  "Some ticket costs are unknown": {
    es: "Se desconoce el coste de algunas tareas",
    fr: "Le coût de certains tickets est inconnu",
    ar: "تكلفة بعض التذاكر غير معروفة",
  },
  "At least one ticket uses a model with no known price, so this sprint has no total. Choose the approve button again to continue anyway.": {
    es: "Al menos una tarea usa un modelo sin precio conocido, así que este sprint no tiene total. Pulse de nuevo el botón de aprobar para continuar igualmente.",
    fr: "Au moins un ticket utilise un modèle sans prix connu : ce sprint n'a donc pas de total. Appuyez de nouveau sur le bouton d'approbation pour continuer malgré tout.",
    ar: "تستخدم تذكرة واحدة على الأقل نموذجًا بلا سعر معروف، لذا لا يوجد إجمالي لهذا السبرنت. اضغط زر الموافقة مرة أخرى للمتابعة رغم ذلك.",
  },
  "Sprint update": {
    es: "Actualización del sprint",
    fr: "Mise à jour du sprint",
    ar: "تحديث السبرنت",
  },
  "Loading sprints…": {
    es: "Cargando sprints…",
    fr: "Chargement des sprints…",
    ar: "جارٍ تحميل السبرنتات…",
  },
  "Sprint:": {
    es: "Sprint:",
    fr: "Sprint :",
    ar: "السبرنت:",
  },
  "Branch:": {
    es: "Rama:",
    fr: "Branche :",
    ar: "الفرع:",
  },
  "SOW Quote:": {
    es: "Presupuesto estimado:",
    fr: "Devis :",
    ar: "عرض السعر:",
  },
  "Unknown": {
    es: "Desconocido",
    fr: "Inconnu",
    ar: "غير معروف",
  },
  "Budget Cap:": {
    es: "Límite de presupuesto:",
    fr: "Plafond de budget :",
    ar: "حد الميزانية:",
  },
  "Six-column CEO Sprint Kanban board": {
    es: "Tablero kanban del sprint de seis columnas",
    fr: "Tableau kanban du sprint à six colonnes",
    ar: "لوحة كانبان للسبرنت من ستة أعمدة",
  },
  "Cost unknown": {
    es: "Coste desconocido",
    fr: "Coût inconnu",
    ar: "التكلفة غير معروفة",
  },
  "Output": {
    es: "Resultado",
    fr: "Résultat",
    ar: "المخرجات",
  },
  "Retry {0}": {
    es: "Reintentar {0}",
    fr: "Réessayer {0}",
    ar: "إعادة محاولة {0}",
  },
  "Retry": {
    es: "Reintentar",
    fr: "Réessayer",
    ar: "إعادة المحاولة",
  },
  "Merged.": {
    es: "Fusionado.",
    fr: "Fusionné.",
    ar: "تم الدمج.",
  },
  "Not merged: the change conflicts with the target branch.": {
    es: "No fusionado: el cambio entra en conflicto con la rama de destino.",
    fr: "Non fusionné : la modification est en conflit avec la branche cible.",
    ar: "لم يُدمج: يتعارض التغيير مع الفرع الهدف.",
  },
  "Not merged: a check failed.": {
    es: "No fusionado: falló una comprobación.",
    fr: "Non fusionné : un contrôle a échoué.",
    ar: "لم يُدمج: فشل أحد الفحوص.",
  },
  "This item was cancelled.": {
    es: "Este elemento se canceló.",
    fr: "Cet élément a été annulé.",
    ar: "أُلغي هذا العنصر.",
  },
  "Nothing is waiting to merge.": {
    es: "No hay nada pendiente de fusionar.",
    fr: "Rien n'attend d'être fusionné.",
    ar: "لا شيء في انتظار الدمج.",
  },
  "Another merge is already running.": {
    es: "Ya hay otra fusión en curso.",
    fr: "Une autre fusion est déjà en cours.",
    ar: "هناك عملية دمج أخرى قيد التنفيذ.",
  },
  "The merge was interrupted. Refresh the list before trying again.": {
    es: "La fusión se interrumpió. Actualice la lista antes de volver a intentarlo.",
    fr: "La fusion a été interrompue. Actualisez la liste avant de réessayer.",
    ar: "انقطعت عملية الدمج. حدّث القائمة قبل المحاولة مرة أخرى.",
  },
  "Finished with status: {0}": {
    es: "Terminado con el estado: {0}",
    fr: "Terminé avec le statut : {0}",
    ar: "انتهى بالحالة: {0}",
  },
  "Unable to load Merge Queue.": {
    es: "No se pudo cargar la cola de fusión.",
    fr: "Impossible de charger la file de fusion.",
    ar: "تعذّر تحميل قائمة انتظار الدمج.",
  },
  "Select a project to inspect its Merge Queue": {
    es: "Seleccione un proyecto para ver su cola de fusión",
    fr: "Sélectionnez un projet pour voir sa file de fusion",
    ar: "اختر مشروعًا لعرض قائمة انتظار الدمج",
  },
  "Merge Queue step failed.": {
    es: "Falló el paso de la cola de fusión.",
    fr: "Échec de l'étape de la file de fusion.",
    ar: "فشلت خطوة قائمة انتظار الدمج.",
  },
  "Spawned repair mission: {0}": {
    es: "Misión de reparación iniciada: {0}",
    fr: "Mission de réparation lancée : {0}",
    ar: "بدأت مهمة إصلاح: {0}",
  },
  "Conflict escalation failed.": {
    es: "No se pudo escalar el conflicto.",
    fr: "Échec de l'escalade du conflit.",
    ar: "تعذّر تصعيد التعارض.",
  },
  "Merge Queue update": {
    es: "Actualización de la cola de fusión",
    fr: "Mise à jour de la file de fusion",
    ar: "تحديث قائمة انتظار الدمج",
  },
  "Merge Queue disabled": {
    es: "Cola de fusión desactivada",
    fr: "File de fusion désactivée",
    ar: "قائمة انتظار الدمج معطّلة",
  },
  "Set {0} on the orchestrator service to enable serialized rebase and conflict repair.": {
    es: "Configure {0} en el servicio orchestrator para activar las fusiones en orden y la reparación de conflictos.",
    fr: "Définissez {0} sur le service orchestrator pour activer les fusions en série et la réparation des conflits.",
    ar: "عيّن {0} في خدمة orchestrator لتفعيل الدمج المتسلسل وإصلاح التعارضات.",
  },
  "Merge Queue error": {
    es: "Error en la cola de fusión",
    fr: "Erreur de la file de fusion",
    ar: "خطأ في قائمة انتظار الدمج",
  },
  "Loading merge queue…": {
    es: "Cargando la cola de fusión…",
    fr: "Chargement de la file de fusion…",
    ar: "جارٍ تحميل قائمة انتظار الدمج…",
  },
  "Approved CTO Review tickets appear here for serialized rebase and preservation-gate checks.": {
    es: "Las tareas aprobadas en la revisión aparecen aquí para fusionarse en orden y comprobarse.",
    fr: "Les tickets approuvés en revue apparaissent ici pour être fusionnés en série et contrôlés.",
    ar: "تظهر هنا التذاكر المعتمدة في المراجعة لدمجها بالتسلسل وفحصها.",
  },
  "Merge queue items table": {
    es: "Tabla de la cola de fusión",
    fr: "Tableau de la file de fusion",
    ar: "جدول قائمة انتظار الدمج",
  },
  "Project merge queue entries with mission, source/target branches, rebase commit, and gate verdict.": {
    es: "Elementos de la cola de fusión con misión, ramas de origen y destino, commit y resultado de las comprobaciones.",
    fr: "Éléments de la file de fusion avec mission, branches source et cible, commit et résultat des contrôles.",
    ar: "عناصر قائمة انتظار الدمج مع المهمة وفرعي المصدر والهدف والإيداع ونتيجة الفحوص.",
  },
  "Mission": {
    es: "Misión",
    fr: "Mission",
    ar: "المهمة",
  },
  "Source → Target": {
    es: "Origen → Destino",
    fr: "Source → Cible",
    ar: "المصدر ← الهدف",
  },
  "Status": {
    es: "Estado",
    fr: "Statut",
    ar: "الحالة",
  },
  "Commit": {
    es: "Commit",
    fr: "Commit",
    ar: "الإيداع",
  },
  "Enqueued": {
    es: "Añadido",
    fr: "Ajouté",
    ar: "وقت الإضافة",
  },
  "Actions": {
    es: "Acciones",
    fr: "Actions",
    ar: "الإجراءات",
  },
  "Conflicts: {0}": {
    es: "Conflictos: {0}",
    fr: "Conflits : {0}",
    ar: "التعارضات: {0}",
  },
  "Contract for {0}": {
    es: "Contrato de {0}",
    fr: "Contrat de {0}",
    ar: "عقد {0}",
  },
  "Contract to approve": {
    es: "Contrato por aprobar",
    fr: "Contrat à approuver",
    ar: "العقد المطلوب اعتماده",
  },
  "Up to ${0} for {1} components, within a ${2} budget.": {
    es: "Hasta ${0} para {1} componentes, dentro de un presupuesto de ${2}.",
    fr: "Jusqu'à ${0} pour {1} composants, dans un budget de ${2}.",
    ar: "حتى ${0} لعدد {1} من المكوّنات ضمن ميزانية ${2}.",
  },
  "Up to ${0} for {1} components. No overall budget is set.": {
    es: "Hasta ${0} para {1} componentes. No hay presupuesto total definido.",
    fr: "Jusqu'à ${0} pour {1} composants. Aucun budget global n'est défini.",
    ar: "حتى ${0} لعدد {1} من المكوّنات. لم تُحدَّد ميزانية إجمالية.",
  },
  "No endpoints": {
    es: "Sin endpoints",
    fr: "Aucun point d'accès",
    ar: "لا توجد نقاط وصول",
  },
  "Database changes": {
    es: "Cambios en la base de datos",
    fr: "Modifications de la base de données",
    ar: "تغييرات قاعدة البيانات",
  },
  "Migration {0}": {
    es: "Migración {0}",
    fr: "Migration {0}",
    ar: "الترحيل {0}",
  },
  "None": {
    es: "Ninguno",
    fr: "Aucune",
    ar: "لا شيء",
  },
  "Unable to load project epics.": {
    es: "No se pudieron cargar las épicas del proyecto.",
    fr: "Impossible de charger les epics du projet.",
    ar: "تعذّر تحميل ملاحم المشروع.",
  },
  "Failed to create full-stack epic.": {
    es: "No se pudo crear la épica.",
    fr: "Échec de la création de l'epic.",
    ar: "تعذّر إنشاء الملحمة.",
  },
  "Failed to approve RFC.": {
    es: "No se pudo aprobar el contrato.",
    fr: "Échec de l'approbation du contrat.",
    ar: "تعذّر اعتماد العقد.",
  },
  "Failed to review prototype view.": {
    es: "No se pudo revisar la vista del prototipo.",
    fr: "Échec de la revue de la vue du prototype.",
    ar: "تعذّرت مراجعة شاشة النموذج الأولي.",
  },
  "Integration verification failed.": {
    es: "Falló la verificación de la integración.",
    fr: "Échec de la vérification de l'intégration.",
    ar: "فشل التحقق من التكامل.",
  },
  "Multi-Department Epics disabled": {
    es: "Épicas multidepartamento desactivadas",
    fr: "Epics multi-départements désactivés",
    ar: "الملاحم متعددة الأقسام معطّلة",
  },
  "Set {0} on the orchestrator service to create and run contract-locked epics.": {
    es: "Configure {0} en el servicio orchestrator para crear y ejecutar épicas con contrato.",
    fr: "Définissez {0} sur le service orchestrator pour créer et exécuter des epics sous contrat.",
    ar: "عيّن {0} في خدمة orchestrator لإنشاء ملاحم مقيّدة بعقد وتشغيلها.",
  },
  "Epic title": {
    es: "Título de la épica",
    fr: "Titre de l'epic",
    ar: "عنوان الملحمة",
  },
  "Epic title (e.g. Inventory Portal)": {
    es: "Título de la épica (p. ej., Portal de inventario)",
    fr: "Titre de l'epic (ex. Portail d'inventaire)",
    ar: "عنوان الملحمة (مثل: بوابة المخزون)",
  },
  "Backend specialist language": {
    es: "Lenguaje del especialista de backend",
    fr: "Langage du spécialiste backend",
    ar: "لغة مختص الواجهة الخلفية",
  },
  "Backend: Python (AGENT-12)": {
    es: "Backend: Python (AGENT-12)",
    fr: "Backend : Python (AGENT-12)",
    ar: "الواجهة الخلفية: Python (AGENT-12)",
  },
  "Backend: Go (AGENT-20)": {
    es: "Backend: Go (AGENT-20)",
    fr: "Backend : Go (AGENT-20)",
    ar: "الواجهة الخلفية: Go (AGENT-20)",
  },
  "Backend: Rust (AGENT-19)": {
    es: "Backend: Rust (AGENT-19)",
    fr: "Backend : Rust (AGENT-19)",
    ar: "الواجهة الخلفية: Rust (AGENT-19)",
  },
  "Backend: Java (AGENT-22)": {
    es: "Backend: Java (AGENT-22)",
    fr: "Backend : Java (AGENT-22)",
    ar: "الواجهة الخلفية: Java (AGENT-22)",
  },
  "Require AGENT-42-DESIGNER Prototype Sign-Off": {
    es: "Exigir la aprobación del prototipo de AGENT-42-DESIGNER",
    fr: "Exiger la validation du prototype d'AGENT-42-DESIGNER",
    ar: "اشتراط اعتماد النموذج الأولي من AGENT-42-DESIGNER",
  },
  "Epic specification prompt": {
    es: "Descripción de la épica",
    fr: "Description de l'epic",
    ar: "وصف الملحمة",
  },
  "Describe API endpoints, SQL tables, and UI workflows...": {
    es: "Describa los endpoints, las tablas SQL y los flujos de la interfaz...",
    fr: "Décrivez les points d'accès, les tables SQL et les parcours de l'interface...",
    ar: "صف نقاط الوصول وجداول SQL ومسارات الواجهة...",
  },
  "Epic operation error": {
    es: "Error en la operación de la épica",
    fr: "Erreur lors de l'opération sur l'epic",
    ar: "خطأ في عملية الملحمة",
  },
  "Loading epics…": {
    es: "Cargando épicas…",
    fr: "Chargement des epics…",
    ar: "جارٍ تحميل الملاحم…",
  },
  "What {0} contains": {
    es: "Qué contiene {0}",
    fr: "Contenu de {0}",
    ar: "محتوى {0}",
  },
  "Type: {0}.": {
    es: "Tipo: {0}.",
    fr: "Type : {0}.",
    ar: "النوع: {0}.",
  },
  "Uses: {0}.": {
    es: "Usa: {0}.",
    fr: "Utilise : {0}.",
    ar: "يستخدم: {0}.",
  },
  "no description": {
    es: "sin descripción",
    fr: "aucune description",
    ar: "لا يوجد وصف",
  },
  "Approve View": {
    es: "Aprobar vista",
    fr: "Approuver la vue",
    ar: "اعتماد الشاشة",
  },
  "Reject {0}": {
    es: "Rechazar {0}",
    fr: "Rejeter {0}",
    ar: "رفض {0}",
  },
  "Reject View": {
    es: "Rechazar vista",
    fr: "Rejeter la vue",
    ar: "رفض الشاشة",
  },
  "Select a project above to configure local Git binding": {
    es: "Seleccione un proyecto arriba para vincular un repositorio Git local",
    fr: "Sélectionnez un projet ci-dessus pour associer un dépôt Git local",
    ar: "اختر مشروعًا أعلاه لربط مستودع Git محلي",
  },
  "Bare Git mirror synced and delta-indexed.": {
    es: "Copia de Git sincronizada e indexada.",
    fr: "Miroir Git synchronisé et indexé.",
    ar: "تمت مزامنة نسخة Git وفهرستها.",
  },
  "Binding failed.": {
    es: "No se pudo vincular.",
    fr: "Échec de l'association.",
    ar: "فشل الربط.",
  },
  "Incremental fetch complete (reparsed={0}, reused={1}).": {
    es: "Sincronización completada (reanalizados: {0}, reutilizados: {1}).",
    fr: "Synchronisation terminée (réanalysés : {0}, réutilisés : {1}).",
    ar: "اكتملت المزامنة (أُعيد تحليلها: {0}، أُعيد استخدامها: {1}).",
  },
  "Incremental sync failed.": {
    es: "Falló la sincronización.",
    fr: "Échec de la synchronisation.",
    ar: "فشلت المزامنة.",
  },
  "Repo:": {
    es: "Repositorio:",
    fr: "Dépôt :",
    ar: "المستودع:",
  },
  "Mirror synced": {
    es: "Copia sincronizada",
    fr: "Miroir synchronisé",
    ar: "تمت مزامنة النسخة",
  },
  "Local Git binding error": {
    es: "Error al vincular el repositorio Git local",
    fr: "Erreur d'association du dépôt Git local",
    ar: "خطأ في ربط مستودع Git المحلي",
  },
  "Budget cap must be a positive USD number.": {
    es: "El límite de presupuesto debe ser un número positivo en USD.",
    fr: "Le plafond de budget doit être un nombre positif en USD.",
    ar: "يجب أن يكون حد الميزانية رقمًا موجبًا بالدولار.",
  },
  "Unable to create Sprint plan.": {
    es: "No se pudo crear el plan del sprint.",
    fr: "Impossible de créer le plan du sprint.",
    ar: "تعذّر إنشاء خطة السبرنت.",
  },
  "Q1 Billing & Audit Refactor": {
    es: "Mejora de facturación y auditoría del T1",
    fr: "Refonte facturation et audit du T1",
    ar: "تحسين الفوترة والتدقيق للربع الأول",
  },
  "Planning...": {
    es: "Planificando...",
    fr: "Planification...",
    ar: "جارٍ التخطيط...",
  },
  "Sprint planning error": {
    es: "Error al planificar el sprint",
    fr: "Erreur de planification du sprint",
    ar: "خطأ في تخطيط السبرنت",
  },
  "Unable to load local Engineering Wiki.": {
    es: "No se pudo cargar la wiki de ingeniería local.",
    fr: "Impossible de charger le wiki d'ingénierie local.",
    ar: "تعذّر تحميل ويكي الهندسة المحلي.",
  },
  "DeepWiki module architecture table": {
    es: "Tabla de módulos de DeepWiki",
    fr: "Tableau des modules DeepWiki",
    ar: "جدول وحدات DeepWiki",
  },
  "Module": {
    es: "Módulo",
    fr: "Module",
    ar: "الوحدة",
  },
  "Language": {
    es: "Lenguaje",
    fr: "Langage",
    ar: "اللغة",
  },
  "Extractor": {
    es: "Extractor",
    fr: "Extracteur",
    ar: "المستخرج",
  },
  "Fan-In": {
    es: "Dependientes",
    fr: "Dépendants",
    ar: "الوحدات المعتمِدة",
  },
  "Symbols": {
    es: "Símbolos",
    fr: "Symboles",
    ar: "الرموز",
  },
  "Business-Rule Dictionary": {
    es: "Diccionario de reglas de negocio",
    fr: "Dictionnaire des règles métier",
    ar: "قاموس قواعد العمل",
  },
  "Rule ID": {
    es: "ID de regla",
    fr: "ID de règle",
    ar: "معرّف القاعدة",
  },
  "Title": {
    es: "Título",
    fr: "Titre",
    ar: "العنوان",
  },
  "Dialect / Lang": {
    es: "Dialecto / Lenguaje",
    fr: "Dialecte / Langage",
    ar: "اللهجة / اللغة",
  },
  "Analyst": {
    es: "Analista",
    fr: "Analyste",
    ar: "المحلل",
  },
  "Source Location": {
    es: "Ubicación en el código",
    fr: "Emplacement dans le code",
    ar: "الموضع في الشيفرة",
  },
  "Hazards: {0}": {
    es: "Riesgos: {0}",
    fr: "Risques : {0}",
    ar: "المخاطر: {0}",
  },
  "Failed to save workflow recording.": {
    es: "No se pudo guardar la grabación del flujo.",
    fr: "Échec de l'enregistrement du parcours.",
    ar: "تعذّر حفظ تسجيل مسار العمل.",
  },
  "Sandbox replay failed.": {
    es: "Falló la repetición en el entorno aislado.",
    fr: "Échec de la relecture dans le bac à sable.",
    ar: "فشلت إعادة التشغيل في البيئة المعزولة.",
  },
  "{0} step(s)": {
    es: "{0} paso(s)",
    fr: "{0} étape(s)",
    ar: "الخطوات: {0}",
  },
  "Fixture / Offline Sandbox": {
    es: "Datos de prueba / entorno sin conexión",
    fr: "Données de test / bac à sable hors ligne",
    ar: "بيانات اختبار / بيئة معزولة دون اتصال",
  },
  "Workflow name": {
    es: "Nombre del flujo",
    fr: "Nom du parcours",
    ar: "اسم مسار العمل",
  },
  "Expected outcome UI text": {
    es: "Texto esperado en la interfaz",
    fr: "Texte attendu dans l'interface",
    ar: "النص المتوقع في الواجهة",
  },
  "Expected UI text (optional)": {
    es: "Texto esperado en la interfaz (opcional)",
    fr: "Texte attendu dans l'interface (facultatif)",
    ar: "النص المتوقع في الواجهة (اختياري)",
  },
  "Clear": {
    es: "Borrar",
    fr: "Effacer",
    ar: "مسح",
  },
  "Commit .spec.ts to workspace": {
    es: "Guardar .spec.ts en el espacio de trabajo",
    fr: "Enregistrer .spec.ts dans l'espace de travail",
    ar: "حفظ ‎.spec.ts في مساحة العمل",
  },
  "Replay {0}: {1}": {
    es: "Repetición {0}: {1}",
    fr: "Relecture {0} : {1}",
    ar: "إعادة التشغيل {0}: {1}",
  },
  "Verified in sandbox-browser:1": {
    es: "Verificado en sandbox-browser:1",
    fr: "Vérifié dans sandbox-browser:1",
    ar: "تم التحقق في sandbox-browser:1",
  },
  "Committed {0}": {
    es: "Guardado {0}",
    fr: "Enregistré {0}",
    ar: "تم حفظ {0}",
  },
  "Confirm Selector Remap": {
    es: "Confirmar el nuevo selector",
    fr: "Confirmer le nouveau sélecteur",
    ar: "تأكيد المحدِّد الجديد",
  },
  "Unable to push verified branch to local repository.": {
    es: "No se pudo enviar la rama verificada al repositorio local.",
    fr: "Impossible de pousser la branche vérifiée vers le dépôt local.",
    ar: "تعذّر دفع الفرع المتحقَّق منه إلى المستودع المحلي.",
  },
  "Branch push blocked": {
    es: "Envío de la rama bloqueado",
    fr: "Envoi de la branche bloqué",
    ar: "تم حظر دفع الفرع",
  },
  "Commit {0} pushed without altering your working tree.": {
    es: "Commit {0} enviado sin modificar sus archivos de trabajo.",
    fr: "Commit {0} poussé sans modifier vos fichiers de travail.",
    ar: "تم دفع الإيداع {0} دون تغيير ملفات عملك.",
  },
  "Comment on old line {0}": {
    es: "Comentar la línea antigua {0}",
    fr: "Commenter l'ancienne ligne {0}",
    ar: "تعليق على السطر القديم {0}",
  },
  "Comment on new line {0}": {
    es: "Comentar la línea nueva {0}",
    fr: "Commenter la nouvelle ligne {0}",
    ar: "تعليق على السطر الجديد {0}",
  },
  "Select line {0} for inline review": {
    es: "Seleccionar la línea {0} para revisarla",
    fr: "Sélectionner la ligne {0} pour la revue",
    ar: "اختيار السطر {0} للمراجعة",
  },
  "Diff layout toggle": {
    es: "Cambiar el diseño de la comparación",
    fr: "Changer la présentation des différences",
    ar: "تبديل عرض الفروق",
  },
  "Remove comment {0}": {
    es: "Quitar el comentario {0}",
    fr: "Supprimer le commentaire {0}",
    ar: "إزالة التعليق {0}",
  },
  "Inline review comment on {0}": {
    es: "Comentario de revisión en {0}",
    fr: "Commentaire de revue sur {0}",
    ar: "تعليق مراجعة على {0}",
  },
  "Specialist mention": {
    es: "Mención de especialista",
    fr: "Mention du spécialiste",
    ar: "الإشارة إلى مختص",
  },
  "Comment severity": {
    es: "Gravedad del comentario",
    fr: "Gravité du commentaire",
    ar: "خطورة التعليق",
  },
  "Review instruction": {
    es: "Instrucción de revisión",
    fr: "Consigne de revue",
    ar: "تعليمات المراجعة",
  },
  "CTO surgical review batch": {
    es: "Lote de revisión del CTO",
    fr: "Lot de revue du CTO",
    ar: "دفعة مراجعة المدير التقني",
  },
  "Contrast: {0}:1": {
    es: "Contraste: {0}:1",
    fr: "Contraste : {0}:1",
    ar: "التباين: {0}:1",
  },
  "Close element director": {
    es: "Cerrar el editor de elementos",
    fr: "Fermer l'éditeur d'éléments",
    ar: "إغلاق محرر العناصر",
  },
  "Visual revision instruction": {
    es: "Instrucción de cambio visual",
    fr: "Consigne de modification visuelle",
    ar: "تعليمات التعديل المرئي",
  },
  "Delta reused: {0} · reparsed: {1}": {
    es: "Reutilizados: {0} · reanalizados: {1}",
    fr: "Réutilisés : {0} · réanalysés : {1}",
    ar: "أُعيد استخدامها: {0} · أُعيد تحليلها: {1}",
  },
  "Local Git binding failed": {
    es: "No se pudo vincular el repositorio Git local",
    fr: "Échec de l'association du dépôt Git local",
    ar: "فشل ربط مستودع Git المحلي",
  },
  "Selected": {
    es: "Seleccionado",
    fr: "Sélectionné",
    ar: "محدّد",
  },
  "Detected": {
    es: "Detectado",
    fr: "Détecté",
    ar: "مكتشَف",
  },
  "Option": {
    es: "Opción",
    fr: "Option",
    ar: "خيار",
  },
  "Saves ~2.6 GB RAM": {
    es: "Ahorra unos 2,6 GB de RAM",
    fr: "Économise environ 2,6 Go de RAM",
    ar: "يوفّر نحو 2.6 غيغابايت من الذاكرة",
  },
  "Sleeps Milvus, Neo4j, and SeaweedFS; keeps Qdrant vectors & local .artifact-store.": {
    es: "Suspende Milvus, Neo4j y SeaweedFS; mantiene los vectores de Qdrant y el .artifact-store local.",
    fr: "Met en veille Milvus, Neo4j et SeaweedFS ; conserve les vecteurs Qdrant et le .artifact-store local.",
    ar: "يوقف Milvus وNeo4j وSeaweedFS مؤقتًا، ويُبقي متجهات Qdrant و‎.artifact-store المحلي.",
  },
  "Read-only on web deployments: detected topology is {0}. Switch profiles using the CLI command below and restart the stack.": {
    es: "Solo lectura en la versión web: la configuración detectada es {0}. Cambie de perfil con el comando de abajo y reinicie el sistema.",
    fr: "Lecture seule en version web : la topologie détectée est {0}. Changez de profil avec la commande ci-dessous et redémarrez la pile.",
    ar: "للقراءة فقط في نسخة الويب: التكوين المكتشَف هو {0}. بدّل الملف الشخصي بالأمر أدناه ثم أعد تشغيل النظام.",
  },
  "Runtime configuration not saved": {
    es: "Configuración de ejecución no guardada",
    fr: "Configuration d'exécution non enregistrée",
    ar: "لم يُحفظ إعداد التشغيل",
  },
  "Runtime configuration updated": {
    es: "Configuración de ejecución actualizada",
    fr: "Configuration d'exécution mise à jour",
    ar: "تم تحديث إعداد التشغيل",
  },
  "Revision applied{0}. Runtime QC passed. Review it before accepting.": {
    es: "Revisión aplicada{0}. El control de calidad se superó. Revísela antes de aceptarla.",
    fr: "Révision appliquée{0}. Le contrôle qualité a réussi. Vérifiez-la avant de l'accepter.",
    ar: "طُبّقت المراجعة{0}. نجح فحص الجودة. راجعها قبل القبول.",
  },
  "Revision applied{0}, but runtime QC did not run. Test it before accepting.": {
    es: "Revisión aplicada{0}, pero el control de calidad no se ejecutó. Pruébela antes de aceptarla.",
    fr: "Révision appliquée{0}, mais le contrôle qualité n'a pas été exécuté. Testez-la avant de l'accepter.",
    ar: "طُبّقت المراجعة{0}، لكن فحص الجودة لم يُجرَ. اختبرها قبل القبول.",
  },
  "Revision saved{0}, but runtime QC returned {1}. The mission still needs attention.": {
    es: "Revisión guardada{0}, pero el control de calidad devolvió {1}. La misión aún requiere atención.",
    fr: "Révision enregistrée{0}, mais le contrôle qualité a renvoyé {1}. La mission nécessite encore votre attention.",
    ar: "حُفظت المراجعة{0}، لكن فحص الجودة أعاد {1}. ما زالت المهمة تحتاج إلى انتباه.",
  },
  "This review could not be saved to the review history.": {
    es: "Esta revisión no se pudo guardar en el historial.",
    fr: "Cette revue n'a pas pu être enregistrée dans l'historique.",
    ar: "تعذّر حفظ هذه المراجعة في السجل.",
  },
  "The revision is taking longer than expected and may still be running. Refresh this page in a few minutes to see whether it was applied.": {
    es: "La revisión está tardando más de lo previsto y puede seguir en curso. Actualice esta página en unos minutos para ver si se aplicó.",
    fr: "La révision prend plus de temps que prévu et est peut-être encore en cours. Actualisez cette page dans quelques minutes pour voir si elle a été appliquée.",
    ar: "تستغرق المراجعة وقتًا أطول من المتوقع وربما لا تزال جارية. حدّث هذه الصفحة بعد بضع دقائق لمعرفة ما إذا كانت قد طُبّقت.",
  },
  "Failed to apply review revisions.": {
    es: "No se pudieron aplicar los cambios de la revisión.",
    fr: "Échec de l'application des révisions.",
    ar: "تعذّر تطبيق تعديلات المراجعة.",
  },
  "Unable to sync bare Git mirror.": {
    es: "No se pudo sincronizar la copia de Git.",
    fr: "Impossible de synchroniser le miroir Git.",
    ar: "تعذّرت مزامنة نسخة Git.",
  },
  "Runtime preference was not saved by the desktop shell.": {
    es: "La aplicación de escritorio no guardó la preferencia.",
    fr: "L'application de bureau n'a pas enregistré la préférence.",
    ar: "لم يحفظ تطبيق سطح المكتب هذا التفضيل.",
  },
  "Failed to save runtime configuration.": {
    es: "No se pudo guardar la configuración de ejecución.",
    fr: "Échec de l'enregistrement de la configuration d'exécution.",
    ar: "تعذّر حفظ إعداد التشغيل.",
  },
  "Failed to load runtime configuration from the desktop shell.": {
    es: "No se pudo cargar la configuración de ejecución desde la aplicación de escritorio.",
    fr: "Échec du chargement de la configuration d'exécution depuis l'application de bureau.",
    ar: "تعذّر تحميل إعداد التشغيل من تطبيق سطح المكتب.",
  },
  "Runtime configuration unavailable": {
    es: "Configuración de ejecución no disponible",
    fr: "Configuration d'exécution indisponible",
    ar: "إعداد التشغيل غير متاح",
  },
  "Unable to launch approved fix mission.": {
    es: "No se pudo iniciar la misión de corrección aprobada.",
    fr: "Impossible de lancer la mission corrective approuvée.",
    ar: "تعذّر بدء مهمة الإصلاح المعتمدة.",
  },
  "Unable to update proposal state.": {
    es: "No se pudo actualizar el estado de la propuesta.",
    fr: "Impossible de mettre à jour l'état de la proposition.",
    ar: "تعذّر تحديث حالة المقترح.",
  },
  "Request failed": {
    es: "La solicitud falló",
    fr: "Échec de la requête",
    ar: "فشل الطلب",
  },
};
