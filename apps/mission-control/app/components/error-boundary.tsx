'use client';

import React, { Component, ErrorInfo, ReactNode } from 'react';

import { sanitizeErrorForDisplay } from '../lib/security';

interface Props {
  children?: ReactNode;
  fallback?: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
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
      const safeDetail = sanitizeErrorForDisplay(
        this.state.error?.message,
        'Unknown error',
      );
      return (
        <div className="error-boundary-fallback" role="alert">
          <h3 className="error-boundary-fallback-title">Panel Error</h3>
          <p className="error-boundary-fallback-detail">
            An error occurred while loading this panel. Detail: {safeDetail}
          </p>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, error: null })}
            className="error-boundary-fallback-retry"
          >
            Retry
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}
