import React from 'react';
import { useAuth } from '../../context/AuthContext';
import AssistantWidget from './AssistantWidget';

/**
 * Mounted once in App.jsx, outside the routes, so the button shows on every layout.
 * Keyed by the signed-in user: logging in or out starts a fresh conversation, so one
 * person's questions are never shown to the next user of the same browser.
 */
export function AssistantMount() {
  const { user } = useAuth();
  return <AssistantWidget key={user?.id ?? 'anonymous'} />;
}

export default AssistantMount;
