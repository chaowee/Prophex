import type { ChatSseLine } from "@/ui/domains/chat/chat-types";
import type { ChatUiUserMessage } from "@/generated/gateway-response-contracts";

interface OpenTurnStreamInput {
  targetSessionId?: string;
  optimisticUser: ChatUiUserMessage | null;
  open: (sessionId: string, onEvent: (line: ChatSseLine) => void, signal: AbortSignal) => Promise<number | null>;
  finalizeOnFailure?: boolean;
  onBeforeStartFailure?: () => void;
}

export type OpenTurnStream = (input: OpenTurnStreamInput) => Promise<void>;
