"use client";

import { useCallback, useLayoutEffect, useRef, useState } from "react";

import { PageHeader } from "../../components/page-header";
import { initialWelcomeMessage } from "./chat-helpers";
import type {
  ChatSession,
  ClarificationPrompt,
  ContinuationContext,
  DisplayFeatureContract,
} from "./chat-types";
import { ChatClarificationPanel } from "./components/ChatClarificationPanel";
import { ChatConversationList } from "./components/ChatConversationList";
import { ChatInputArea } from "./components/ChatInputArea";
import { ChatSidebar } from "./components/ChatSidebar";
import { ChatSowSection } from "./components/ChatSowSection";
import { ChatStatusBanners } from "./components/ChatStatusBanners";
import { useChatBootstrap, type QcBlockerContext } from "./hooks/useChatBootstrap";
import { useChatLaunch } from "./hooks/useChatLaunch";
import { useChatRepoAttachments } from "./hooks/useChatRepoAttachments";
import { useChatSessions } from "./hooks/useChatSessions";
import { useChatWorkflow } from "./hooks/useChatWorkflow";

export default function ChatPage() {
  const continueMissionRef = useRef<string | null>(null);
  const resolveBlockedRef = useRef<string | null>(null);
  const [continuationContext, setContinuationContext] =
    useState<ContinuationContext | null>(null);
  const [qcBlockerContext, setQcBlockerContext] = useState<QcBlockerContext | null>(null);
  const [input, setInput] = useState("");
  const [contract, setContract] = useState<DisplayFeatureContract | null>(null);
  const [clarificationPrompt, setClarificationPrompt] =
    useState<ClarificationPrompt | null>(null);
  const [error, setError] = useState<string | null>(null);

  const {
    messages,
    setMessages,
    activeSessionId,
    setActiveSessionId,
    groupedSessions,
    saveCurrentSession,
  } = useChatSessions(contract);

  const {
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
  } = useChatRepoAttachments({ setError, setMessages });

  const {
    thinking,
    sendMessage,
    handleEditClarificationAnswers,
    handleProceedWithClarificationDefaults,
    handleSubmitClarificationAnswers,
  } = useChatWorkflow({
    input,
    setInput,
    files,
    messages,
    setMessages,
    contract,
    setContract,
    clarificationPrompt,
    setClarificationPrompt,
    continuationContext,
    qcBlockerContext,
    setQcBlockerContext,
    preferredOfficialType,
    repoImportRef,
    readFilesAsText,
    setError,
  });

  const { launching, confirmAndLaunch } = useChatLaunch({
    files,
    contract,
    continuationContext,
    preferredOfficialType,
    continueMissionRef,
    repoImportRef,
    readFilesAsText,
    setError,
  });

  const sendMessageRef = useRef(sendMessage);
  useLayoutEffect(() => {
    sendMessageRef.current = sendMessage;
  }, [sendMessage]);

  useChatBootstrap({
    continueMissionRef,
    resolveBlockedRef,
    repoImportRef,
    sendMessageRef,
    setContinuationContext,
    setQcBlockerContext,
    setRepoImport,
    setPreferredOfficialType,
    setMessages,
    setInput,
    setContract,
    setClarificationPrompt,
    setFiles,
    setActiveSessionId,
    setError,
  });

  const loadSession = useCallback(
    (session: ChatSession) => {
      saveCurrentSession(); // Persist current before switching.
      setMessages(session.messages);
      setActiveSessionId(session.id);
      setContract(session.contract ?? null);
      setClarificationPrompt(null);
      setContinuationContext(null);
      setQcBlockerContext(null);
      continueMissionRef.current = null;
      resolveBlockedRef.current = null;
      clearAttachments();
      setInput("");
      setError(null);
    },
    [clearAttachments, saveCurrentSession, setActiveSessionId, setMessages],
  );

  const resetConversation = useCallback(() => {
    saveCurrentSession();
    setMessages([initialWelcomeMessage()]);
    setContract(null);
    setClarificationPrompt(null);
    setContinuationContext(null);
    setQcBlockerContext(null);
    continueMissionRef.current = null;
    resolveBlockedRef.current = null;
    clearAttachments();
    setInput("");
    setError(null);
    setActiveSessionId(null);
  }, [clearAttachments, saveCurrentSession, setActiveSessionId, setMessages]);

  return (
    <div className="page shell-page">
      <PageHeader
        compact
        eyebrow="PM Agent Chat"
        title="Mission Intake Conversation"
        description="Describe new work or attach a project ZIP to rework, port, or update existing software. Accept the Statement of Work before the factory starts."
      />

      <div className="chat-layout">
        <ChatSidebar
          groupedSessions={groupedSessions}
          activeSessionId={activeSessionId}
          resetConversation={resetConversation}
          loadSession={loadSession}
        />

        <div className="chat-main chat-studio-grid">
          <div className="chat-conversation-column">
            <ChatConversationList messages={messages} thinking={thinking} />

            <ChatInputArea
              input={input}
              setInput={setInput}
              files={files}
              addFiles={addFiles}
              repoImporting={repoImporting}
              repoImport={repoImport}
              preferredOfficialType={preferredOfficialType}
              importAttachedZip={importAttachedZip}
              importRepoSourceLocation={importAttachedSource}
              sendMessage={sendMessage}
              thinking={thinking}
              launching={launching}
              error={error}
            />

            <ChatStatusBanners
              continuationContext={continuationContext}
              contract={contract}
              clarificationPrompt={clarificationPrompt}
              qcBlockerContext={qcBlockerContext}
              thinking={thinking}
              launching={launching}
              resetConversation={resetConversation}
              confirmAndLaunch={confirmAndLaunch}
            />

            {clarificationPrompt && (
              <ChatClarificationPanel
                clarificationPrompt={clarificationPrompt}
                handleProceedWithClarificationDefaults={
                  handleProceedWithClarificationDefaults
                }
                handleSubmitClarificationAnswers={handleSubmitClarificationAnswers}
                handleEditClarificationAnswers={handleEditClarificationAnswers}
                thinking={thinking}
                launching={launching}
                panelTitle={qcBlockerContext ? "PM QC Blocker Resolution" : undefined}
                statusChipLabel={qcBlockerContext ? "QC Decision Required" : undefined}
                submitButtonLabel={
                  qcBlockerContext ? "Apply Decision & Resume Build" : undefined
                }
                defaultsButtonLabel={
                  qcBlockerContext ? "Proceed with Recommended Option" : undefined
                }
                editButtonLabel={qcBlockerContext ? "Customize Response" : undefined}
              />
            )}
          </div>

          <div className="chat-sow-column">
            <ChatSowSection
              contract={contract}
              hasClarificationPrompt={Boolean(clarificationPrompt)}
              continuationContext={continuationContext}
              launching={launching}
              confirmAndLaunch={confirmAndLaunch}
              setContract={setContract}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
