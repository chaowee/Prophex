import { Component, type ReactNode } from "react";
import { Button } from "@/ui/primitives/button/Button";
import { tStatic } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";

interface ErrorBoundaryProps {
  children: ReactNode;
  compact?: boolean;
  resetKey?: string | number;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false });
    }
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo) {
    logger.error("Render error caught by ErrorBoundary", {
      error: error instanceof Error ? error.message : String(error),
      componentStack: errorInfo?.componentStack ?? "",
    });
  }

  render() {
    if (this.state.hasError) {
      // compact 模式用于页面级 ErrorBoundary：不撑满视口，支持就地重试。
      if (this.props.compact) {
        return (
          <div className="page-shell" role="alert" style={{ padding: "2rem", textAlign: "center" }}>
            <h2>{tStatic("页面出错")}</h2>
            <p style={{ marginBottom: "1rem", color: "var(--text-2)" }}>{tStatic("请切换页面或重试。")}</p>
            <Button size="compact" onClick={() => this.setState({ hasError: false })}>
              {tStatic("重试")}
            </Button>
          </div>
        );
      }
      return (
        <div
          className="page-shell"
          style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: "100vh" }}
        >
          <div role="alert" style={{ textAlign: "center" }}>
            <h2>{tStatic("出错了")}</h2>
            <p style={{ marginBottom: "1rem", color: "var(--text-2)" }}>{tStatic("请切换页面或重试。")}</p>
            <Button
              size="compact"
              onClick={() => {
                this.setState({ hasError: false });
                window.location.reload();
              }}
            >
              {tStatic("重试")}
            </Button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
