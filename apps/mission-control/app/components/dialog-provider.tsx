"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";

interface ConfirmOptions {
  title: string;
  message: string;
  confirmText?: string;
  cancelText?: string;
  /** When true the confirm button uses danger styling (red). Default: false. */
  dangerous?: boolean;
}

interface DialogContextType {
  confirm: (options: ConfirmOptions) => Promise<boolean>;
}

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

const DialogContext = createContext<DialogContextType | undefined>(undefined);

export function DialogProvider({ children }: { children: ReactNode }) {
  const [isOpen, setIsOpen] = useState(false);
  const [options, setOptions] = useState<ConfirmOptions | null>(null);
  const resolveRef = useRef<((value: boolean) => void) | null>(null);

  const dialogTitleId = useId();
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const confirmButtonRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const confirm = useCallback((opts: ConfirmOptions): Promise<boolean> => {
    if (resolveRef.current) {
      const priorResolve = resolveRef.current;
      resolveRef.current = null;
      priorResolve(false);
    }
    setOptions(opts);
    setIsOpen(true);
    return new Promise<boolean>((resolve) => {
      resolveRef.current = resolve;
    });
  }, []);

  const handleClose = useCallback((value: boolean) => {
    setIsOpen(false);
    const pending = resolveRef.current;
    resolveRef.current = null;
    pending?.(value);
  }, []);

  // Focus management: trap focus inside dialog while open, restore on close.
  useEffect(() => {
    if (!isOpen) return undefined;

    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    confirmButtonRef.current?.focus();

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        handleClose(false);
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      const container = dialogRef.current;
      if (!container) {
        return;
      }
      const focusable = Array.from(
        container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      ).filter((el) => el.offsetParent !== null || el === document.activeElement);
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || !container.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !container.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      previousFocusRef.current?.focus();
    };
  }, [handleClose, isOpen]);

  useEffect(() => {
    return () => {
      if (resolveRef.current) {
        const pending = resolveRef.current;
        resolveRef.current = null;
        pending(false);
      }
    };
  }, []);

  const contextValue = useMemo<DialogContextType>(() => ({ confirm }), [confirm]);

  return (
    <DialogContext.Provider value={contextValue}>
      {children}
      {isOpen && options && (
        <div
          className="confirm-dialog-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) handleClose(false);
          }}
        >
          <div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby={dialogTitleId}
            className="confirm-dialog"
          >
            <div className="confirm-dialog-body">
              <h3 id={dialogTitleId}>{options.title}</h3>
              <p>{options.message}</p>
            </div>
            <div className="confirm-dialog-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={() => handleClose(false)}
              >
                {options.cancelText ?? "Keep Running"}
              </button>
              <button
                ref={confirmButtonRef}
                type="button"
                className={options.dangerous ? "danger-button" : "primary-button"}
                onClick={() => handleClose(true)}
              >
                {options.confirmText ?? "Confirm"}
              </button>
            </div>
          </div>
        </div>
      )}
    </DialogContext.Provider>
  );
}

export function useConfirm() {
  const context = useContext(DialogContext);
  if (!context) {
    throw new Error("useConfirm must be used within a DialogProvider");
  }
  return context.confirm;
}
