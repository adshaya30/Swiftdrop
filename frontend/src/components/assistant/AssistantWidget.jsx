import React, { useCallback, useEffect, useId, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline';
import CloseIcon from '@mui/icons-material/Close';
import SendIcon from '@mui/icons-material/Send';
import { tokens } from '../../theme/theme';
import { MAX_MESSAGE_CHARS, errorMessageFor, sendChat } from './assistantApi';

export const EXAMPLE_QUESTIONS = ['How much to send 2 kg to Kandy?', 'What areas do you deliver to?'];
export const READ_ONLY_NOTE = 'I can look things up but cannot make changes.';

const BUTTON_SIZE = 56;
const EDGE_GAP = 16;
// Above the app bars and the mobile drawer (MUI 1100/1200), below dialogs (1300).
const Z_INDEX = 1250;

/**
 * FR-AI-010: floating assistant on every page. The conversation lives only in this
 * component's state (no localStorage, sessionStorage or cookies). Replies are
 * rendered as plain text.
 */
export function AssistantWidget() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const buttonRef = useRef(null);
  const inputRef = useRef(null);
  const listRef = useRef(null);
  const wasOpen = useRef(false);
  const panelId = useId();
  const titleId = useId();

  // Focus moves into the panel when it opens and back to the button when it closes.
  useEffect(() => {
    if (open) {
      inputRef.current?.focus();
    } else if (wasOpen.current) {
      buttonRef.current?.focus();
    }
    wasOpen.current = open;
  }, [open]);

  useEffect(() => {
    const list = listRef.current;
    if (list && typeof list.scrollTo === 'function') {
      list.scrollTo({ top: list.scrollHeight });
    }
  }, [messages, loading]);

  const send = useCallback(async (text) => {
    const content = text.trim();
    if (!content || loading || content.length > MAX_MESSAGE_CHARS) {
      return;
    }
    const conversation = [...messages, { role: 'user', content }];
    setMessages(conversation);
    setInput('');
    setError(null);
    setLoading(true);
    try {
      const data = await sendChat(conversation);
      const reply = data && typeof data.reply === 'string' && data.reply.trim() ? data.reply : null;
      if (!reply) {
        throw new Error('empty reply');
      }
      setMessages((current) => [...current, { role: 'assistant', content: reply }]);
    } catch (err) {
      setError(errorMessageFor(err));
    } finally {
      setLoading(false);
    }
  }, [loading, messages]);

  const handleKeyDown = (event) => {
    // Enter sends; Shift+Enter adds a new line.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent?.isComposing) {
      event.preventDefault();
      send(input);
    }
  };

  const handlePanelKeyDown = (event) => {
    if (event.key === 'Escape') {
      event.stopPropagation();
      setOpen(false);
    }
  };

  const remaining = MAX_MESSAGE_CHARS - input.length;

  return (
    <>
      {/* Keeps the last content of every page scrollable above the floating button across mobile/tablet/desktop. */}
      <Box aria-hidden="true" data-testid="assistant-spacer" sx={{ height: BUTTON_SIZE + EDGE_GAP * 3 }} />

      {open && (
        <Paper
          id={panelId}
          role="dialog"
          aria-modal="false"
          aria-labelledby={titleId}
          elevation={8}
          onKeyDown={handlePanelKeyDown}
          sx={{
            position: 'fixed',
            right: { xs: 8, sm: EDGE_GAP },
            bottom: BUTTON_SIZE + EDGE_GAP * 2,
            width: { xs: 'calc(100vw - 16px)', sm: 380 },
            maxWidth: 'calc(100vw - 16px)',
            height: { xs: 'min(560px, calc(100dvh - 104px))', sm: 'min(560px, calc(100vh - 120px))' },
            display: 'flex',
            flexDirection: 'column',
            borderRadius: tokens.radius.card,
            border: `1px solid ${tokens.palette.border}`,
            overflow: 'hidden',
            zIndex: Z_INDEX,
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', px: 2, py: 1,
            backgroundColor: tokens.palette.navy, color: '#FFFFFF' }}>
            <Typography id={titleId} component="h2" sx={{ fontWeight: 600, fontSize: '1rem' }}>
              SwiftDrop assistant
            </Typography>
            <IconButton aria-label="Close assistant" onClick={() => setOpen(false)}
              sx={{ color: '#FFFFFF', width: 44, height: 44 }}>
              <CloseIcon />
            </IconButton>
          </Box>

          <Typography variant="body2" sx={{ px: 2, py: 1, color: tokens.palette.mutedText,
            backgroundColor: tokens.palette.softOrange, borderBottom: `1px solid ${tokens.palette.border}` }}>
            {READ_ONLY_NOTE}
          </Typography>

          <Box
            ref={listRef}
            data-testid="assistant-messages"
            aria-live="polite"
            aria-relevant="additions"
            sx={{ flex: 1, overflowY: 'auto', px: 2, py: 1.5, display: 'flex', flexDirection: 'column', gap: 1 }}
          >
            {messages.length === 0 && (
              <Box>
                <Typography variant="body2" sx={{ color: tokens.palette.mutedText, mb: 1 }}>
                  Ask about tracking, prices or the areas we serve. Try:
                </Typography>
                <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
                  {EXAMPLE_QUESTIONS.map((question) => (
                    <Chip key={question} label={question} onClick={() => send(question)} clickable
                      disabled={loading}
                      sx={{ minHeight: 44, height: 'auto', '& .MuiChip-label': { whiteSpace: 'normal', py: 1 } }} />
                  ))}
                </Box>
              </Box>
            )}
            {messages.map((message, index) => (
              <Box
                key={index}
                data-testid={`assistant-message-${message.role}`}
                sx={{
                  alignSelf: message.role === 'user' ? 'flex-end' : 'flex-start',
                  maxWidth: '85%',
                  px: 1.5,
                  py: 1,
                  borderRadius: tokens.radius.control,
                  backgroundColor: message.role === 'user' ? tokens.palette.primary : tokens.palette.mutedSurface,
                  color: message.role === 'user' ? '#FFFFFF' : tokens.palette.text,
                }}
              >
                {/* Plain text only: never HTML from the model. */}
                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                  {message.content}
                </Typography>
              </Box>
            ))}
            {loading && (
              <Box role="status" sx={{ display: 'flex', alignItems: 'center', gap: 1, color: tokens.palette.mutedText }}>
                <CircularProgress size={16} />
                <Typography variant="body2">Looking that up...</Typography>
              </Box>
            )}
            {error && (
              <Typography role="alert" variant="body2" sx={{ color: tokens.palette.destructive }}>
                {error}
              </Typography>
            )}
          </Box>

          <Box component="form" onSubmit={(event) => { event.preventDefault(); send(input); }}
            sx={{ display: 'flex', alignItems: 'flex-end', gap: 1, p: 1.5, borderTop: `1px solid ${tokens.palette.border}` }}>
            <TextField
              inputRef={inputRef}
              value={input}
              onChange={(event) => setInput(event.target.value.slice(0, MAX_MESSAGE_CHARS))}
              onKeyDown={handleKeyDown}
              placeholder="Type your question"
              multiline
              maxRows={4}
              fullWidth
              size="small"
              helperText={`${input.length}/${MAX_MESSAGE_CHARS}`}
              slotProps={{
                htmlInput: { maxLength: MAX_MESSAGE_CHARS, 'aria-label': 'Message to the assistant' },
                formHelperText: { 'aria-live': remaining <= 20 ? 'polite' : 'off', sx: { textAlign: 'right', mx: 0 } },
              }}
            />
            <IconButton type="submit" aria-label="Send message" disabled={loading || !input.trim()}
              sx={{ width: 44, height: 44, mb: 3, color: tokens.palette.primary }}>
              <SendIcon />
            </IconButton>
          </Box>
        </Paper>
      )}

      <Button
        ref={buttonRef}
        onClick={() => setOpen((value) => !value)}
        aria-label={open ? 'Close SwiftDrop assistant' : 'Open SwiftDrop assistant'}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        variant="contained"
        sx={{
          position: 'fixed',
          right: EDGE_GAP,
          bottom: EDGE_GAP,
          width: BUTTON_SIZE,
          minWidth: BUTTON_SIZE,
          height: BUTTON_SIZE,
          borderRadius: '50%',
          p: 0,
          zIndex: Z_INDEX,
          backgroundColor: tokens.palette.primary,
          boxShadow: '0 6px 16px rgba(15, 23, 42, 0.25)',
          '&:hover': { backgroundColor: tokens.palette.primaryHover },
          '&:focus-visible': { boxShadow: tokens.focusRing },
        }}
      >
        {open ? <CloseIcon /> : <ChatBubbleOutlineIcon />}
      </Button>
    </>
  );
}

export default AssistantWidget;
