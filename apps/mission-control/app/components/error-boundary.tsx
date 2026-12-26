'use client';

import React, { Component, type ContextType, type ErrorInfo, type ReactNode } from 'react';

import { DEFAULT_LOCALE, t as translateMessage } from '../lib/i18n';
import { sanitizeErrorForDisplay } from '../lib/security';
import { LocaleContext } from './locale-provider';

interface Props {
  children?: ReactNode;
  fallback?: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  public static contextType = LocaleContext;
  declare context: ContextType<typeof LocaleContext>;

  public state: State = {
    hasError: false,
    error: null,
  };

  public static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error('ErrorBoundary caught an error:', error, errorInfo);
  }

  public render() {
    if (this.state.hasError) {
      if (this.props.fallback) {
        return this.props.fallback;
      }
      const translate =
        this.context?.t ??
        ((key, params) => translateMessage(key, params, DEFAULT_LOCALE));
      const safeDetail = sanitizeErrorForDisplay(
        this.state.error?.message,
        translate('error.unknown'),
      );
      return (
        <div className="error-boundary-fallback" role="alert">
          <h3 className="error-boundary-fallback-title">
            {translate('error.panelTitle')}
          </h3>
          <p className="error-boundary-fallback-detail">
            {translate('error.panelDetail', { detail: safeDetail })}
          </p>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, error: null })}
            className="error-boundary-fallback-retry"
          >
            {translate('common.retry')}
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}
