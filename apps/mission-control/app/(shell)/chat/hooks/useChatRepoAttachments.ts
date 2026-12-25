"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  createRepoZipReview,
  createWorkspaceReview,
  importRepoSource,
  importRepoZip,
} from "../../../lib/api-client";
import {
  isProjectZipFile,
  type OfficialFactoryMissionType,
} from "../../../lib/chat-repo-import";
import { sanitizeUserText } from "../../../lib/security";
import type { RepoReviewResponse } from "../../../lib/types";
import { isBinaryFile, makeId, safeFileName } from "../chat-helpers";
import type { ChatMessage } from "../chat-types";

export interface UseChatRepoAttachmentsParams {
  setError: React.Dispatch<React.SetStateAction<string | null>>;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
}

export function useChatRepoAttachments({
  setError,
  setMessages,
}: UseChatRepoAttachmentsParams) {
  const mountedRef = useRef(true);
  const zipArchiveRef = useRef<File | null>(null);
  const repoImportRef = useRef<RepoReviewResponse | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [repoImport, setRepoImport] = useState<RepoReviewResponse | null>(null);
  const [repoImporting, setRepoImporting] = useState(false);
  const [preferredOfficialType, setPreferredOfficialType] =
    useState<OfficialFactoryMissionType | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const importAttachedZip = useCallback(
    async (archiveFile: File) => {
      setRepoImporting(true);
      setError(null);
      zipArchiveRef.current = archiveFile;
      try {
        const importData = new FormData();
        importData.set("archive", archiveFile);
        importData.set(
          "display_name",
          sanitizeUserText(archiveFile.name.replace(/\.zip$/i, "")),
        );
        importData.set("source_ref", "main");
        importData.set("subdirectory", "/");
        const imported = await importRepoZip(importData);
        if (!mountedRef.current) return;
        const selected = imported.files.slice(0, 120).map((file) => ({
          path: file.path,
          overlay_action: "include" as const,
          language: file.language,
          bytes: file.bytes,
          estimated_lines: file.estimated_lines,
        }));
        if (selected.length === 0) {
          throw new Error("The ZIP did not contain any reviewable source files.");
        }
        const reviewData = new FormData();
        reviewData.set("archive", archiveFile);
        reviewData.set("display_name", imported.repository.display_name);
        reviewData.set("source_ref", imported.repository.source_ref);
        reviewData.set("subdirectory", imported.stats.selected_subdirectory || "/");
        reviewData.set("archive_sha256", imported.repository.archive_sha256);
        reviewData.set("mission_type", "update");
        reviewData.set("description", "Imported through PM chat");
        reviewData.set("selected_files", JSON.stringify(selected));
        if (imported.repository.workspace_id) {
          reviewData.set("workspace_id", imported.repository.workspace_id);
        }
        if (imported.repository.base_commit) {
          reviewData.set("base_commit", imported.repository.base_commit);
        }
        const review = await createRepoZipReview(reviewData);
        if (!mountedRef.current) return;
        repoImportRef.current = review;
        setRepoImport(review);
        setPreferredOfficialType((current) => current ?? "IMPORT_MODERNIZE");
        setMessages((current) => [
          ...current,
          {
            id: makeId("pm-zip"),
            role: "pm",
            text:
              `Imported ${review.repository.display_name}: ${review.source_stats.bundled_files} files ready for the SOW. ` +
              "Tell me whether this is a rework, port, update, or analysis.",
            ts: new Date().toISOString(),
          },
        ]);
      } catch (importError) {
        if (!mountedRef.current) return;
        setError(
          importError instanceof Error
            ? importError.message
            : "Unable to import project ZIP.",
        );
        repoImportRef.current = null;
        setRepoImport(null);
      } finally {
        if (mountedRef.current) {
          setRepoImporting(false);
        }
      }
    },
    [setError, setMessages],
  );

  const importAttachedSource = useCallback(
    async (params: { localPath?: string; gitUrl?: string }) => {
      setRepoImporting(true);
      setError(null);
      zipArchiveRef.current = null;
      try {
        const imported = await importRepoSource({
          localPath: params.localPath,
          gitUrl: params.gitUrl,
          subdirectory: "/",
        });
        if (!mountedRef.current) return;
        const workspaceId = imported.repository.workspace_id;
        if (!workspaceId) {
          throw new Error("Orchestrator did not return a Git workspace identifier.");
        }
        const selected = imported.files.slice(0, 120).map((file) => ({
          path: file.path,
          overlay_action: "include" as const,
        }));
        const review = await createWorkspaceReview({
          workspaceId,
          subdirectory: imported.stats.selected_subdirectory || "/",
          missionType: "update",
          description: "Imported through PM chat workspace",
          selectedFiles: selected.length > 0 ? selected : undefined,
          sourceRef: imported.repository.source_ref,
          displayName: imported.repository.display_name,
        });
        if (!mountedRef.current) return;
        repoImportRef.current = review;
        setRepoImport(review);
        setPreferredOfficialType((current) => current ?? "IMPORT_MODERNIZE");
        setMessages((current) => [
          ...current,
          {
            id: makeId("pm-ws"),
            role: "pm",
            text:
              `Imported ${review.repository.display_name} into workspace ${workspaceId}: ` +
              `${review.source_stats.bundled_files} files ready for the SOW. ` +
              "Tell me whether this is a rework, port, update, or analysis.",
            ts: new Date().toISOString(),
          },
        ]);
      } catch (importError) {
        if (!mountedRef.current) return;
        setError(
          importError instanceof Error
            ? importError.message
            : "Unable to import repository source.",
        );
        repoImportRef.current = null;
        setRepoImport(null);
      } finally {
        if (mountedRef.current) {
          setRepoImporting(false);
        }
      }
    },
    [setError, setMessages],
  );

  const addFiles = useCallback(
    (items: FileList | File[]) => {
      const incoming = Array.from(items);
      if (incoming.length === 0) {
        return;
      }
      const maxFileBytes = 5 * 1024 * 1024;
      const maxTotalBytes = 20 * 1024 * 1024;
      const zip = incoming.find((file) => isProjectZipFile(file));
      const rest = incoming.filter((file) => !isProjectZipFile(file));
      if (rest.length > 0) {
        const accepted: File[] = [];
        const rejected: string[] = [];
        let runningTotal = files.reduce((sum, item) => sum + item.size, 0);
        for (const candidate of rest) {
          if (candidate.size > maxFileBytes) {
            rejected.push(`${safeFileName(candidate)} (> 5 MB)`);
            continue;
          }
          if (runningTotal + candidate.size > maxTotalBytes) {
            rejected.push(`${safeFileName(candidate)} (20 MB total limit)`);
            continue;
          }
          runningTotal += candidate.size;
          accepted.push(candidate);
        }
        if (rejected.length > 0) {
          setError(`Skipped oversized attachment(s): ${rejected.join(", ")}.`);
        }
        if (accepted.length > 0) {
          setFiles((current) => [...current, ...accepted].slice(0, 20));
        }
      }
      if (zip) {
        void importAttachedZip(zip);
      }
    },
    [files, importAttachedZip, setError],
  );

  const readFilesAsText = useCallback(async (fileList: File[]): Promise<string> => {
    if (fileList.length === 0) {
      return "";
    }
    const maxAttachmentBytes = 5 * 1024 * 1024;
    const readable = fileList.filter((file) => !isProjectZipFile(file));
    if (readable.length === 0) {
      return repoImportRef.current?.source_code ?? "";
    }
    const parts = await Promise.all(
      readable.map(
        (file) =>
          new Promise<string>((resolve) => {
            const name = safeFileName(file);
            if (file.size > maxAttachmentBytes) {
              resolve(`// --- ${name} --- (skipped: exceeds 5 MB attachment cap)`);
              return;
            }
            const reader = new FileReader();
            if (isBinaryFile(file)) {
              reader.onload = () =>
                resolve(`// --- ${name} (binary) ---\n${reader.result as string}`);
              reader.onerror = () => resolve(`// --- ${name} --- (unreadable)`);
              reader.readAsDataURL(file);
            } else {
              reader.onload = () =>
                resolve(`// --- ${name} ---\n${reader.result as string}`);
              reader.onerror = () => resolve(`// --- ${name} --- (unreadable)`);
              reader.readAsText(file);
            }
          }),
      ),
    );
    return parts.join("\n\n");
  }, []);

  const clearAttachments = useCallback(() => {
    repoImportRef.current = null;
    zipArchiveRef.current = null;
    setRepoImport(null);
    setPreferredOfficialType(null);
    setFiles([]);
  }, []);

  return {
    files,
    setFiles,
    repoImport,
    setRepoImport,
    repoImportRef,
    repoImporting,
    preferredOfficialType,
    setPreferredOfficialType,
    addFiles,
    importAttachedZip,
    importAttachedSource,
    readFilesAsText,
    clearAttachments,
  };
}
