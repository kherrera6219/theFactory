"use client";

import { useEffect, useRef, useState } from "react";
import { OperatorAuthErrorAction } from "../../../components/operator-auth-error-action";
import { Panel } from "../../../components/panel";
import { SystemMessage } from "../../../components/status";
import type { OfficialFactoryMissionType } from "../../../lib/chat-repo-import";
import type { RepoReviewResponse } from "../../../lib/types";
import { isRasterImageFile, safeFileName } from "../chat-helpers";

function FileChipPreview({ file }: { file: File }) {
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!isRasterImageFile(file)) return;

    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string" && reader.result.startsWith("data:image/")) {
        setPreviewUrl(reader.result);
      }
    };
    reader.readAsDataURL(file);

    return () => {
      reader.abort();
    };
  }, [file]);

  const sizeKb = Math.max(1, Math.round(file.size / 1024));
  const label = safeFileName(file);
  const safeImageSrc =
    previewUrl && /^data:image\/(png|jpeg|jpg|gif|webp|bmp);base64,[A-Za-z0-9+/=]+$/.test(previewUrl)
      ? previewUrl
      : null;

  return (
    <li
      className="chip-item"
      style={{
        display: "inline-flex",
        flexDirection: "column",
        gap: "6px",
        padding: "12px",
        border: "1px solid var(--border-strong)",
        borderRadius: "8px",
        background: "var(--bg-elevated)",
        color: "var(--ink)",
      }}
    >
      <span style={{ fontSize: "12px", fontWeight: "bold" }}>
        {label} ({sizeKb}KB)
      </span>
      {safeImageSrc && (
        <img
          src={safeImageSrc}
          alt={label}
          style={{
            maxWidth: "200px",
            maxHeight: "150px",
            objectFit: "contain",
            borderRadius: "4px",
            marginTop: "4px",
          }}
        />
      )}
    </li>
  );
}

export interface ChatInputAreaProps {
  input: string;
  setInput: (value: string) => void;
  files: File[];
  addFiles: (fileList: FileList | File[]) => void;
  repoImporting: boolean;
  repoImport: RepoReviewResponse | null;
  preferredOfficialType: OfficialFactoryMissionType | null;
  importAttachedZip: (zip: File) => Promise<void>;
  importRepoSourceLocation?: (params: { localPath?: string; gitUrl?: string }) => Promise<void>;
  sendMessage: () => Promise<void>;
  thinking: boolean;
  launching: boolean;
  error: string | null;
}

export function ChatInputArea({
  input,
  setInput,
  files,
  addFiles,
  repoImporting,
  repoImport,
  preferredOfficialType,
  importAttachedZip,
  importRepoSourceLocation,
  sendMessage,
  thinking,
  launching,
  error,
}: ChatInputAreaProps) {
  const [sourceOpen, setSourceOpen] = useState(false);
  const [sourceValue, setSourceValue] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    textareaRef.current?.focus();
  }, []);

  async function submitWorkspaceLocation() {
    if (!importRepoSourceLocation) return;
    const trimmed = sourceValue.trim();
    if (!trimmed) return;
    const isGitUrl = /^(https?:\/\/|ssh:\/\/|git@|file:\/\/)/i.test(trimmed);
    await importRepoSourceLocation(isGitUrl ? { gitUrl: trimmed } : { localPath: trimmed });
    setSourceValue("");
    setSourceOpen(false);
  }

  return (
    <Panel title="Message & Files">
      <div
        className="drop-zone"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          addFiles(event.dataTransfer.files);
        }}
      >
        Drag and drop files here, or attach a project ZIP to import existing software.
      </div>
      <div className="attach-actions">
      <label className="file-input-label">
        <span>Choose files</span>
        <input
          type="file"
          multiple
          accept=".zip,application/zip,text/plain,text/*,.py,.js,.ts,.go,.rs,.java"
          className="sr-only"
          aria-label="Choose files or a project ZIP to attach"
          onChange={(event) => {
            if (event.target.files) {
              addFiles(event.target.files);
            }
          }}
        />
      </label>
      <label className="file-input-label">
        <span>{repoImporting ? "Importing ZIP..." : "Attach project (ZIP)"}</span>
        <input
          type="file"
          accept=".zip,application/zip"
          className="sr-only"
          aria-label="Attach a project ZIP for rework, port, or update"
          disabled={repoImporting || launching}
          onChange={(event) => {
            const zip = event.target.files?.[0];
            if (zip) {
              void importAttachedZip(zip);
            }
            event.currentTarget.value = "";
          }}
        />
      </label>
      {importRepoSourceLocation && (
        <button
          type="button"
          className="secondary-button"
          disabled={repoImporting || launching}
          onClick={() => setSourceOpen((open) => !open)}
        >
          {sourceOpen ? "Cancel folder/Git" : "Attach folder or Git URL"}
        </button>
      )}
      </div>
      {sourceOpen && importRepoSourceLocation && (
        <div className="repo-url-row" style={{ marginTop: "10px", display: "flex", gap: "8px" }}>
          <input
            type="text"
            value={sourceValue}
            onChange={(event) => setSourceValue(event.target.value)}
            placeholder="Local folder path (C:/repo) or Git URL (https://github.com/org/repo.git)"
            aria-label="Local repository path or Git URL"
            style={{ flex: 1 }}
            disabled={repoImporting || launching}
          />
          <button
            type="button"
            disabled={repoImporting || launching || !sourceValue.trim()}
            onClick={() => void submitWorkspaceLocation()}
          >
            {repoImporting ? "Importing..." : "Attach Workspace"}
          </button>
        </div>
      )}
      {repoImport && (
        <p className="muted" style={{ marginTop: "8px" }}>
          Imported project: {repoImport.repository.display_name} · {repoImport.source_stats.bundled_files} files
          {repoImport.repository.workspace_id ? ` · workspace ${repoImport.repository.workspace_id}` : ""}
          {preferredOfficialType ? ` · ${preferredOfficialType}` : ""}
        </p>
      )}
      {files.length > 0 && (
        <ul
          className="chip-list"
          aria-label="Attached files"
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "10px",
            listStyle: "none",
            padding: 0,
            marginTop: "12px",
            marginBottom: "12px",
          }}
        >
          {files.map((file, idx) => (
            <FileChipPreview key={`${file.name}-${idx}`} file={file} />
          ))}
        </ul>
      )}
      <label htmlFor="chat-input" className="chat-input-label">Message</label>
      <textarea
        ref={textareaRef}
        id="chat-input"
        value={input}
        rows={4}
        onChange={(event) => setInput(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            void sendMessage();
          }
        }}
        placeholder="Describe what to build, or what to change in the attached project…"
      />
      <div className="chat-send-row">
        <button type="button" onClick={() => void sendMessage()} disabled={thinking || launching}>
          {thinking ? "Sending..." : "Send"}
        </button>
      </div>
      {error && (
        <SystemMessage tone="warning" title="Message needs attention">
          <p>{error}</p>
          <OperatorAuthErrorAction error={error} />
        </SystemMessage>
      )}
    </Panel>
  );
}
