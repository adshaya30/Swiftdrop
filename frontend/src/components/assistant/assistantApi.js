import { apiRequest } from '../../api/http';

/** FR-AI-001 / FR-AI-010: limits shared with the ai-assistant service. */
export const MAX_MESSAGE_CHARS = 500;
/** Matches AI_HISTORY_LIMIT (10): only the most recent messages are sent. */
export const HISTORY_LIMIT = 10;

export const UNAVAILABLE_MESSAGE = 'The assistant is unavailable right now';
export const RATE_LIMITED_MESSAGE = 'Too many questions in a short time. Please wait a moment and try again.';

/**
 * Builds the request body: the last HISTORY_LIMIT messages, each within the
 * 500-character limit (long assistant replies are shortened, never the user's text).
 */
export function buildChatMessages(conversation) {
  return conversation
    .slice(-HISTORY_LIMIT)
    .map(({ role, content }) => ({ role, content: content.slice(0, MAX_MESSAGE_CHARS) }));
}

/**
 * POST /api/v1/assistant/chat through apiRequest, so the access token is attached
 * when the visitor is logged in and omitted otherwise. A 401 never triggers the
 * login redirect (skipAuthRefresh).
 */
export function sendChat(conversation) {
  return apiRequest('POST', '/api/v1/assistant/chat', {
    body: { messages: buildChatMessages(conversation) },
    skipAuthRefresh: true,
  });
}

/** Maps any failure to a short user-facing text; no technical details are shown. */
export function errorMessageFor(error) {
  if (error && error.status === 429) {
    return RATE_LIMITED_MESSAGE;
  }
  return UNAVAILABLE_MESSAGE;
}
