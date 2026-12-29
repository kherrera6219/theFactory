"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";

import { PageHeader } from "../../components/page-header";
import { SystemMessage } from "../../components/status";
import {
  approveReviewArtifact,
  createRepoZipReview,
  createWorkspaceReview,
  importRepoSource,
  importRepoZip,
  verifyReviewApproval,
} from "../../lib/api-client";
import {
  REPO_HANDOFF_STORAGE_KEY,
  buildRepoPmHandoff,
  officialMissionTypeFromRepoChoice,
} from "../../lib/chat-repo-import";
import { assessRepoReadiness } from "../../lib/repo-readiness";
import { sanitizeUserText } from "../../lib/security";
import type { RepoImportResponse, RepoReviewResponse, ReviewApprovalReceipt } from "../../lib/types";
import { RepoRulesSuggestionBanner } from "./components/RepoRulesSuggestionBanner";
import { RepoStepHandoff } from "./components/RepoStepHandoff";
import { RepoStepImport } from "./components/RepoStepImport";
import { RepoStepReview } from "./components/RepoStepReview";
import { RepoStepSelectFiles } from "./components/RepoStepSelectFiles";
import type {
  RepoFile,
  RepoFileOverlayAction,
  RepoMissionType,
  RepoSourceMode,
} from "./components/types";

export default function RepoImportPage() {
  const router = useRouter();

  const [sourceMode, setSourceMode] = useState<RepoSourceMode>("zip");
  // A file chosen before hydration would bypass the change handler.
  const [interactive, setInteractive] = useState(false);
  useEffect(() => setInteractive(true), []);
  const [archiveFile, setArchiveFile] = useState<File | null>(null);
  const [localPath, setLocalPath] = useState("");
  const [gitUrl, setGitUrl] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [sourceRef, setSourceRef] = useState("main");
  const [subdirectory, setSubdirectory] = useState("/");
  const [maxFiles, setMaxFiles] = useState(300);
  const [fileFilter, setFileFilter] = useState("");
  const [files, setFiles] = useState<RepoFile[]>([]);
  const [importSnapshot, setImportSnapshot] = useState<RepoImportResponse | null>(null);
  const [missionType, setMissionType] = useState<RepoMissionType | null>(null);
  const [portTargetLanguage, setPortTargetLanguage] = useState("");
  const [description, setDescription] = useState("");
  const [reviewPreview, setReviewPreview] = useState<RepoReviewResponse | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const [approvalReceipt, setApprovalReceipt] = useState<ReviewApprovalReceipt | null>(null);
  const [approving, setApproving] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importLogs, setImportLogs] = useState<string[]>([]);
  const [importComplete, setImportComplete] = useState(false);
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedFiles = useMemo(() => files.filter((item) => item.selected), [files]);
  const selectedLines = useMemo(
    () => selectedFiles.reduce((sum, item) => sum + item.estimatedLines, 0),
    [selectedFiles],
  );
  const overlayCounts = useMemo(
    () =>
      selectedFiles.reduce(
        (summary, file) => {
          summary[file.overlayAction] += 1;
          return summary;
        },
        { include: 0, reference: 0, exclude: 0 } as Record<RepoFileOverlayAction, number>,
      ),
    [selectedFiles],
  );
  const normalizedFilter = sanitizeUserText(fileFilter).toLowerCase();
  const visibleFiles = useMemo(() => {
    if (!normalizedFilter) {
      return files;
    }
    return files.filter((item) => item.path.toLowerCase().includes(normalizedFilter));
  }, [files, normalizedFilter]);

  const readinessReport = useMemo(() => assessRepoReadiness(files), [files]);

  function resetReviewGate() {
    setApprovalReceipt(null);
    setReviewPreview(null);
  }

  function resetImportResults() {
    setImportSnapshot(null);
    setFiles([]);
    setImportLogs([]);
    setImportComplete(false);
    setMissionType(null);
    setPortTargetLanguage("");
    setDescription("");
    resetReviewGate();
  }

  function selectMissionType(nextMissionType: RepoMissionType) {
    if (missionType !== nextMissionType) {
      resetReviewGate();
    }
    setMissionType(nextMissionType);
    if (nextMissionType !== "port") {
      setPortTargetLanguage("");
    }
    setError(null);
  }

  function updateMissionDescription(nextDescription: string) {
    if (description !== nextDescription) {
      resetReviewGate();
    }
    setDescription(nextDescription);
    setError(null);
  }

  async function importRepository() {
    if (sourceMode === "zip") {
      if (!archiveFile) {
        setError("Select a repository .zip archive before import.");
        return;
      }
      if (!archiveFile.name.toLowerCase().endsWith(".zip")) {
        setError("Repository archive must be a .zip file.");
        return;
      }
    } else if (sourceMode === "local") {
      if (!localPath.trim()) {
        setError("Enter a local folder path before import.");
        return;
      }
    } else if (!gitUrl.trim()) {
      setError("Enter a Git repository URL before import.");
      return;
    }

    setError(null);
    setImporting(true);
    setImportComplete(false);
    setImportLogs([
      sourceMode === "zip"
        ? "Validating repository ZIP upload..."
        : sourceMode === "local"
          ? "Validating local directory path..."
          : "Cloning Git repository into baseline workspace...",
      "Indexing repository entries...",
    ]);
    setImportSnapshot(null);
    setFiles([]);
    setMissionType(null);
    setDescription("");
    resetReviewGate();

    try {
      let payload: RepoImportResponse;
      if (sourceMode === "zip" && archiveFile) {
        const formData = new FormData();
        formData.set("archive", archiveFile);
        formData.set("display_name", sanitizeUserText(displayName));
        formData.set("source_ref", sanitizeUserText(sourceRef));
        formData.set("subdirectory", sanitizeUserText(subdirectory) || "/");
        formData.set("max_files", String(maxFiles));
        payload = await importRepoZip(formData);
      } else {
        payload = await importRepoSource({
          ...(sourceMode === "local"
            ? { localPath: sanitizeUserText(localPath) }
            : { gitUrl: sanitizeUserText(gitUrl) }),
          displayName: sanitizeUserText(displayName) || undefined,
          ref: sanitizeUserText(sourceRef) || undefined,
          subdirectory: sanitizeUserText(subdirectory) || "/",
          maxFiles,
        });
      }
      setImportSnapshot(payload);
      setImportLogs(payload.logs);
      setFiles(
        payload.files.map((file) => ({
          path: file.path,
          language: file.language,
          bytes: file.bytes,
          estimatedLines: file.estimated_lines,
          selected: false,
          overlayAction: "include",
        })),
      );
      setImportComplete(true);
    } catch (importError) {
      setError(
        importError instanceof Error ? importError.message : "Repository import failed unexpectedly.",
      );
      setImportLogs((current) => [...current, "Import failed."]);
    } finally {
      setImporting(false);
    }
  }

  function toggleFile(path: string) {
    setFiles((current) =>
      current.map((item) => {
        if (item.path !== path) return item;
        const nextSelected = !item.selected;
        return {
          ...item,
          selected: nextSelected,
          overlayAction: nextSelected ? item.overlayAction : "exclude",
        };
      }),
    );
    setError(null);
    resetReviewGate();
  }

  function updateOverlay(path: string, overlayAction: RepoFileOverlayAction) {
    setFiles((current) =>
      current.map((item) =>
        item.path !== path
          ? item
          : { ...item, overlayAction, selected: overlayAction !== "exclude" },
      ),
    );
    setError(null);
    resetReviewGate();
  }

  function selectTopFiles(count: number) {
    setFiles((current) =>
      current.map((item, index) => ({
        ...item,
        selected: index < count,
        overlayAction: index < count ? "include" : "exclude",
      })),
    );
    setError(null);
    resetReviewGate();
  }

  function clearSelection() {
    setFiles((current) =>
      current.map((item) => ({ ...item, selected: false, overlayAction: "exclude" })),
    );
    setError(null);
    resetReviewGate();
  }

  async function generateReview() {
    if (!importSnapshot || (!archiveFile && !importSnapshot.repository.workspace_id)) {
      setError("Import a repository before generating repository review.");
      return;
    }
    if (selectedFiles.length === 0) {
      setError("Select at least one file before generating repository review.");
      return;
    }
    if (!missionType) {
      setError("Select a mission type before generating repository review.");
      return;
    }
    if (
      (missionType === "add_feature" || missionType === "update") &&
      sanitizeUserText(description).length < 3
    ) {
      setError("Provide a mission description for Add Feature or Update before review.");
      return;
    }

    setError(null);
    setReviewing(true);
    setApprovalReceipt(null);

    try {
      const reviewSelection = selectedFiles
        .filter((file) => file.overlayAction !== "exclude")
        .map((file) => ({
          path: file.path,
          overlay_action: (file.overlayAction === "reference" ? "reference" : "include") as
            | "include"
            | "reference",
          language: file.language,
          bytes: file.bytes,
          estimated_lines: file.estimatedLines,
        }));
      let preview: RepoReviewResponse;
      if (archiveFile && sourceMode === "zip") {
        const formData = new FormData();
        formData.set("archive", archiveFile);
        formData.set("display_name", importSnapshot.repository.display_name || sanitizeUserText(displayName));
        formData.set("source_ref", importSnapshot.repository.source_ref || sanitizeUserText(sourceRef));
        formData.set("subdirectory", importSnapshot.stats.selected_subdirectory || sanitizeUserText(subdirectory) || "/");
        formData.set("archive_sha256", importSnapshot.repository.archive_sha256);
        formData.set("mission_type", missionType);
        if (missionType === "port" && portTargetLanguage) {
          formData.set("target_language", portTargetLanguage);
        }
        formData.set("description", sanitizeUserText(description));
        formData.set("selected_files", JSON.stringify(reviewSelection));
        if (importSnapshot.repository.workspace_id) {
          formData.set("workspace_id", importSnapshot.repository.workspace_id);
        }
        if (importSnapshot.repository.base_commit) {
          formData.set("base_commit", importSnapshot.repository.base_commit);
        }
        preview = await createRepoZipReview(formData);
      } else if (importSnapshot.repository.workspace_id) {
        preview = await createWorkspaceReview({
          workspaceId: importSnapshot.repository.workspace_id,
          subdirectory:
            importSnapshot.stats.selected_subdirectory || sanitizeUserText(subdirectory) || "/",
          missionType,
          targetLanguage: missionType === "port" && portTargetLanguage ? portTargetLanguage : undefined,
          description: sanitizeUserText(description),
          selectedFiles: reviewSelection.map((file) => ({
            path: file.path,
            overlay_action: file.overlay_action,
          })),
          sourceRef: importSnapshot.repository.source_ref || sanitizeUserText(sourceRef),
          displayName: importSnapshot.repository.display_name || sanitizeUserText(displayName),
        });
      } else {
        throw new Error("Missing workspace_id or archive for review.");
      }
      setReviewPreview(preview);
    } catch (reviewError) {
      setError(
        reviewError instanceof Error ? reviewError.message : "Unable to generate repository review.",
      );
      setReviewPreview(null);
    } finally {
      setReviewing(false);
    }
  }

  async function applyReviewGate() {
    if (!reviewPreview) {
      setError("Generate and inspect the review output before applying the gate.");
      return;
    }
    setError(null);
    setApproving(true);
    try {
      const receipt = await approveReviewArtifact({
        scope: "repo",
        fingerprint: reviewPreview.review_fingerprint,
        summary: `Repository review approved for ${reviewPreview.files.length} selected file(s).`,
        metadata: {
          request_id: reviewPreview.request_id,
          repository: reviewPreview.repository,
          requested_target_language: reviewPreview.requested_target_language,
          selected_files: reviewPreview.files.map((file) => ({
            path: file.path,
            overlay_action: file.overlay_action,
          })),
        },
      });
      setApprovalReceipt(receipt);
    } catch (approvalError) {
      setError(
        approvalError instanceof Error ? approvalError.message : "Unable to persist repository approval.",
      );
      setApprovalReceipt(null);
    } finally {
      setApproving(false);
    }
  }

  async function launchRepoMission() {
    if (!missionType) {
      setError("Select a mission type before launch.");
      return;
    }
    if (selectedFiles.length === 0) {
      setError("Select at least one file to include in the mission.");
      return;
    }
    if (!approvalReceipt) {
      setError("Apply Step 3 review gate before launching the mission.");
      return;
    }
    if (!reviewPreview || reviewPreview.review_fingerprint !== approvalReceipt.fingerprint) {
      setError("Repository review changed after gate approval. Reapply the review gate before launch.");
      return;
    }
    if (
      (missionType === "add_feature" || missionType === "update") &&
      sanitizeUserText(description).length < 3
    ) {
      setError("Provide a mission description for Add Feature or Update.");
      return;
    }

    setError(null);
    setLaunching(true);
    try {
      await verifyReviewApproval({
        scope: "repo",
        approvalId: approvalReceipt.approval_id,
        fingerprint: approvalReceipt.fingerprint,
        receiptDigest: approvalReceipt.receipt_digest,
      });
      const missionPrompt =
        sanitizeUserText(description) ||
        `Run ${missionType} mission for ${selectedFiles.length} files from ${reviewPreview.repository.display_name}.`;
      const handoff = buildRepoPmHandoff({
        officialMissionType: officialMissionTypeFromRepoChoice(missionType),
        description: missionPrompt,
        review: reviewPreview,
        approval: {
          approval_id: approvalReceipt.approval_id,
          fingerprint: approvalReceipt.fingerprint,
          receipt_digest: approvalReceipt.receipt_digest,
        },
      });
      window.sessionStorage.setItem(REPO_HANDOFF_STORAGE_KEY, JSON.stringify(handoff));
      router.push("/chat?fromRepo=1");
    } catch (launchError) {
      if (launchError instanceof Error && /approval/i.test(launchError.message)) {
        setApprovalReceipt(null);
      }
      setError(launchError instanceof Error ? launchError.message : "Unable to launch repo mission.");
    } finally {
      setLaunching(false);
    }
  }

  const step2Locked = !importComplete;
  const step3Locked = !importComplete || selectedFiles.length === 0;
  const step4Locked =
    step3Locked ||
    !approvalReceipt ||
    !reviewPreview ||
    reviewPreview.review_fingerprint !== approvalReceipt.fingerprint;

  return (
    <div className="page shell-page">
      <PageHeader
        compact
        eyebrow="Repository Import & Workspace"
        title="Repository Intake and Mission Configuration"
        description="Import a repository ZIP archive, local directory, or Git URL into a Git-backed baseline workspace, review scope, then launch with the PM Agent."
      />

      <RepoStepImport
        sourceMode={sourceMode}
        onSelectSourceMode={(mode) => {
          setSourceMode(mode);
          resetImportResults();
          setError(null);
        }}
        interactive={interactive}
        archiveFile={archiveFile}
        onArchiveChange={(file) => {
          setArchiveFile(file);
          resetImportResults();
          setError(null);
        }}
        localPath={localPath}
        onLocalPathChange={(value) => {
          setLocalPath(value);
          resetImportResults();
          setError(null);
        }}
        gitUrl={gitUrl}
        onGitUrlChange={(value) => {
          setGitUrl(value);
          resetImportResults();
          setError(null);
        }}
        displayName={displayName}
        onDisplayNameChange={setDisplayName}
        sourceRef={sourceRef}
        onSourceRefChange={setSourceRef}
        subdirectory={subdirectory}
        onSubdirectoryChange={setSubdirectory}
        maxFiles={maxFiles}
        onMaxFilesChange={setMaxFiles}
        importing={importing}
        onImport={() => void importRepository()}
        importSnapshot={importSnapshot}
        importLogs={importLogs}
      />

      <RepoRulesSuggestionBanner conventions={importSnapshot?.discovered_conventions} />

      <RepoStepSelectFiles
        locked={step2Locked}
        fileFilter={fileFilter}
        onFileFilterChange={setFileFilter}
        visibleFiles={visibleFiles}
        selectedCount={selectedFiles.length}
        selectedLines={selectedLines}
        overlayCounts={overlayCounts}
        readinessReport={readinessReport}
        onToggleFile={toggleFile}
        onUpdateOverlay={updateOverlay}
        onSelectTopFiles={selectTopFiles}
        onClearSelection={clearSelection}
      />

      <RepoStepReview
        locked={step3Locked}
        missionType={missionType}
        onSelectMissionType={selectMissionType}
        portTargetLanguage={portTargetLanguage}
        onPortTargetLanguageChange={(language) => {
          setPortTargetLanguage(language);
          resetReviewGate();
          setError(null);
        }}
        description={description}
        onDescriptionChange={updateMissionDescription}
        selectedFiles={selectedFiles}
        reviewing={reviewing}
        onGenerateReview={() => void generateReview()}
        approving={approving}
        onApplyReviewGate={() => void applyReviewGate()}
        reviewPreview={reviewPreview}
        approvalReceipt={approvalReceipt}
      />

      <RepoStepHandoff
        locked={step4Locked}
        missionType={missionType}
        reviewPreview={reviewPreview}
        approvalReceipt={approvalReceipt}
        launching={launching}
        onLaunch={() => void launchRepoMission()}
      />

      {error && (
        <SystemMessage tone="critical" title="Repository workflow needs attention">
          {error}
        </SystemMessage>
      )}
    </div>
  );
}
