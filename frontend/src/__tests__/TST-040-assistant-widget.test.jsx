import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import React from 'react';
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import { ThemeProvider } from '@mui/material/styles';
import { theme } from '../theme/theme';
import { AuthProvider } from '../context/AuthContext';
import { clearAccessToken, getAccessToken } from '../api/http';
import App from '../App';
import AssistantMount from '../components/assistant/AssistantMount';
import { EXAMPLE_QUESTIONS, READ_ONLY_NOTE } from '../components/assistant/AssistantWidget';
import {
  HISTORY_LIMIT,
  MAX_MESSAGE_CHARS,
  RATE_LIMITED_MESSAGE,
  UNAVAILABLE_MESSAGE,
  buildChatMessages,
} from '../components/assistant/assistantApi';

const CHAT_PATH = '/api/v1/assistant/chat';
const TOKEN = 'test-access-token';
const CUSTOMER = { id: 'u-1', role: 'CUSTOMER', fullName: 'Test Customer', email: 'c@example.test' };

function jsonResponse(status, body) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': status >= 400 ? 'application/problem+json' : 'application/json' },
  });
}

/**
 * fetch mock routed by URL. `chat` decides the assistant answer; the refresh call
 * decides whether the visitor is logged in.
 */
function installFetch({ loggedIn = false, chat } = {}) {
  const fetchMock = vi.fn(async (url, options = {}) => {
    const path = String(url);
    if (path.endsWith('/api/v1/auth/refresh')) {
      return loggedIn
        ? jsonResponse(200, { accessToken: TOKEN, user: CUSTOMER })
        : jsonResponse(401, { code: 'UNAUTHENTICATED', detail: 'No session' });
    }
    if (path.endsWith(CHAT_PATH)) {
      return chat ? chat(JSON.parse(options.body), options) : jsonResponse(200, { reply: 'ok', usedTools: [] });
    }
    return jsonResponse(404, { code: 'NOT_FOUND' });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function chatCalls(fetchMock) {
  return fetchMock.mock.calls.filter(([url]) => String(url).endsWith(CHAT_PATH));
}

function renderWidget() {
  return render(
    <ThemeProvider theme={theme}>
      <BrowserRouter>
        <AuthProvider>
          <AssistantMount />
        </AuthProvider>
      </BrowserRouter>
    </ThemeProvider>,
  );
}

async function openWidget() {
  fireEvent.click(await screen.findByRole('button', { name: 'Open SwiftDrop assistant' }));
  return screen.findByRole('dialog', { name: 'SwiftDrop assistant' });
}

function input() {
  return screen.getByRole('textbox', { name: 'Message to the assistant' });
}

function type(text) {
  fireEvent.change(input(), { target: { value: text } });
}

function pressEnter(options = {}) {
  fireEvent.keyDown(input(), { key: 'Enter', code: 'Enter', ...options });
}

describe('TST-040 FR-AI-010 AI assistant chat widget', () => {
  beforeEach(() => {
    clearAccessToken();
    window.history.pushState({}, '', '/');
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it('shows the floating button on a public layout page', async () => {
    installFetch();
    window.history.pushState({}, '', '/track');
    render(<App />);
    expect(await screen.findByRole('button', { name: 'Open SwiftDrop assistant' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Open SwiftDrop assistant' })).toHaveLength(1);
  });

  it('shows the floating button on a dashboard layout page for a logged-in customer', async () => {
    installFetch({ loggedIn: true });
    window.history.pushState({}, '', '/profile');
    render(<App />);
    await waitFor(() => expect(getAccessToken()).toBe(TOKEN));
    await waitFor(() => expect(document.querySelector('main')).not.toBeNull());
    expect(window.location.pathname).toBe('/profile');
    expect(screen.getByRole('button', { name: 'Open SwiftDrop assistant' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Open SwiftDrop assistant' })).toHaveLength(1);
  });

  it('opens with focus in the input and closes with the close button and with Escape', async () => {
    installFetch();
    renderWidget();
    const toggle = await screen.findByRole('button', { name: 'Open SwiftDrop assistant' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');

    await openWidget();
    expect(input()).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Close SwiftDrop assistant' })).toHaveAttribute('aria-expanded', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Close assistant' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open SwiftDrop assistant' })).toHaveFocus();

    await openWidget();
    fireEvent.keyDown(input(), { key: 'Escape', code: 'Escape' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows the read-only note and an aria-live message area', async () => {
    installFetch();
    renderWidget();
    const dialog = await openWidget();
    expect(within(dialog).getByText(READ_ONLY_NOTE)).toBeInTheDocument();
    expect(READ_ONLY_NOTE).toBe('I can look things up but cannot make changes.');
    expect(screen.getByTestId('assistant-messages')).toHaveAttribute('aria-live', 'polite');
  });

  it('Enter sends the message, Shift+Enter does not', async () => {
    const fetchMock = installFetch({ chat: () => jsonResponse(200, { reply: 'LKR 650.00', usedTools: [] }) });
    renderWidget();
    await openWidget();

    type('Where is my parcel?');
    pressEnter({ shiftKey: true });
    expect(chatCalls(fetchMock)).toHaveLength(0);

    pressEnter();
    expect(await screen.findByText('LKR 650.00')).toBeInTheDocument();
    const calls = chatCalls(fetchMock);
    expect(calls).toHaveLength(1);
    expect(calls[0][1].method).toBe('POST');
    expect(JSON.parse(calls[0][1].body)).toEqual({ messages: [{ role: 'user', content: 'Where is my parcel?' }] });
    expect(input()).toHaveValue('');
  });

  it('limits input to 500 characters and shows a counter', async () => {
    installFetch();
    renderWidget();
    await openWidget();
    expect(input()).toHaveAttribute('maxLength', String(MAX_MESSAGE_CHARS));
    type('x'.repeat(MAX_MESSAGE_CHARS + 25));
    expect(input().value).toHaveLength(MAX_MESSAGE_CHARS);
    expect(screen.getByText(`${MAX_MESSAGE_CHARS}/${MAX_MESSAGE_CHARS}`)).toBeInTheDocument();
  });

  it('shows a loading state while waiting and disables sending', async () => {
    let release;
    installFetch({
      chat: () => new Promise((resolve) => {
        release = () => resolve(jsonResponse(200, { reply: 'Done', usedTools: [] }));
      }),
    });
    renderWidget();
    await openWidget();
    type('What areas do you deliver to?');
    pressEnter();

    expect(await screen.findByRole('status')).toHaveTextContent('Looking that up...');
    expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled();

    await act(async () => release());
    expect(await screen.findByText('Done')).toBeInTheDocument();
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it.each([
    ['503 ASSISTANT_UNAVAILABLE', () => jsonResponse(503, { code: 'ASSISTANT_UNAVAILABLE', detail: 'x' })],
    ['500 error', () => jsonResponse(500, { code: 'INTERNAL_ERROR' })],
    ['network failure', () => { throw new TypeError('Failed to fetch'); }],
    ['empty reply', () => jsonResponse(200, { reply: '', usedTools: [] })],
  ])('shows exactly the unavailable message on %s', async (_label, chat) => {
    installFetch({ chat });
    renderWidget();
    await openWidget();
    type('Hello');
    pressEnter();
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toBe('The assistant is unavailable right now');
    expect(UNAVAILABLE_MESSAGE).toBe('The assistant is unavailable right now');
  });

  it('shows a polite wait message on 429', async () => {
    installFetch({ chat: () => jsonResponse(429, { code: 'RATE_LIMITED', detail: 'Too many requests' }) });
    renderWidget();
    await openWidget();
    type('Hello');
    pressEnter();
    expect((await screen.findByRole('alert')).textContent).toBe(RATE_LIMITED_MESSAGE);
    expect(RATE_LIMITED_MESSAGE).toMatch(/please wait a moment and try again/i);
  });

  it('a 401 from the assistant never redirects an anonymous visitor to /login', async () => {
    const fetchMock = installFetch({ chat: () => jsonResponse(401, { code: 'UNAUTHENTICATED' }) });
    window.history.pushState({}, '', '/track');
    renderWidget();
    await openWidget();
    type('Hello');
    pressEnter();
    expect((await screen.findByRole('alert')).textContent).toBe(UNAVAILABLE_MESSAGE);
    expect(window.location.pathname).toBe('/track');
    // Only the initial session check, no refresh triggered by the chat 401.
    const refreshes = fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/api/v1/auth/refresh'));
    expect(refreshes).toHaveLength(1);
  });

  it('example chips send their own text', async () => {
    const fetchMock = installFetch();
    renderWidget();
    await openWidget();
    for (const question of EXAMPLE_QUESTIONS) {
      expect(screen.getByRole('button', { name: question })).toBeInTheDocument();
    }
    expect(EXAMPLE_QUESTIONS).toEqual(['How much to send 2 kg to Kandy?', 'What areas do you deliver to?']);

    fireEvent.click(screen.getByRole('button', { name: EXAMPLE_QUESTIONS[0] }));
    await screen.findByText('ok');
    const body = JSON.parse(chatCalls(fetchMock)[0][1].body);
    expect(body.messages).toEqual([{ role: 'user', content: 'How much to send 2 kg to Kandy?' }]);
  });

  it('sends the Authorization header when logged in', async () => {
    const fetchMock = installFetch({ loggedIn: true });
    renderWidget();
    // Wait for the session restore (the widget is re-keyed to the user) before opening.
    await waitFor(() => expect(getAccessToken()).toBe(TOKEN));
    await act(async () => {});
    await openWidget();
    type('List my parcels');
    pressEnter();
    await screen.findByText('ok');
    expect(chatCalls(fetchMock)[0][1].headers.Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it('sends no Authorization header when anonymous', async () => {
    const fetchMock = installFetch();
    renderWidget();
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    await openWidget();
    type('Track SD-7K2M9QX4TB');
    pressEnter();
    await screen.findByText('ok');
    expect(chatCalls(fetchMock)[0][1].headers).not.toHaveProperty('Authorization');
  });

  it('writes nothing to localStorage, sessionStorage or cookies', async () => {
    installFetch();
    const local = vi.spyOn(window.localStorage.__proto__, 'setItem');
    const cookieBefore = document.cookie;
    renderWidget();
    await openWidget();
    type('Hello');
    pressEnter();
    await screen.findByText('ok');
    expect(local).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(document.cookie).toBe(cookieBefore);
  });

  it('renders HTML in a reply as plain text', async () => {
    const reply = '<img src=x onerror="alert(1)"><b>bold</b>';
    installFetch({ chat: () => jsonResponse(200, { reply, usedTools: [] }) });
    renderWidget();
    await openWidget();
    type('Hello');
    pressEnter();
    const bubble = await screen.findByText(reply);
    expect(bubble.textContent).toBe(reply);
    const dialog = screen.getByRole('dialog');
    expect(dialog.querySelector('img')).toBeNull();
    expect(dialog.querySelector('b')).toBeNull();
  });

  it('sends only the last 10 messages, ending with the user message', async () => {
    let n = 0;
    const fetchMock = installFetch({
      chat: () => {
        n += 1;
        return jsonResponse(200, { reply: `answer ${n}`, usedTools: [] });
      },
    });
    renderWidget();
    await openWidget();
    for (let i = 1; i <= 6; i += 1) {
      type(`question ${i}`);
      pressEnter();
      await screen.findByText(`answer ${i}`);
    }
    const calls = chatCalls(fetchMock);
    const last = JSON.parse(calls[calls.length - 1][1].body).messages;
    expect(last).toHaveLength(HISTORY_LIMIT);
    expect(last[last.length - 1]).toEqual({ role: 'user', content: 'question 6' });
    expect(last[0]).toEqual({ role: 'assistant', content: 'answer 1' });
  });

  it('buildChatMessages keeps the last 10 and shortens long assistant replies to 500 characters', () => {
    const conversation = Array.from({ length: 13 }, (_, i) => ({
      role: i % 2 === 0 ? 'user' : 'assistant',
      content: i === 5 ? 'y'.repeat(900) : `m${i}`,
    }));
    const sent = buildChatMessages(conversation);
    expect(sent).toHaveLength(10);
    expect(sent[0].content).toBe('m3');
    expect(sent[2].content).toHaveLength(MAX_MESSAGE_CHARS);
    expect(sent[sent.length - 1]).toEqual({ role: 'user', content: 'm12' });
  });
});
