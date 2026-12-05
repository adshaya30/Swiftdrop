import React, { useState } from 'react';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Typography from '@mui/material/Typography';
import ContentCopyOutlinedIcon from '@mui/icons-material/ContentCopyOutlined';
import CheckOutlinedIcon from '@mui/icons-material/CheckOutlined';
import { tokens } from '../../../theme/theme';

/**
 * Short explanation of the API-only order flow with the token request example (SRS 3.6, FR-AUTH-019, UC-M04).
 * Orders are created through the API only; this dashboard has no create-order form (master prompt section 10).
 * The example uses placeholders, never a real secret.
 */

const codeSx = {
  m: 0,
  p: 2,
  overflowX: 'auto',
  maxWidth: '100%',
  borderRadius: tokens.radius.control,
  backgroundColor: tokens.palette.navy,
  color: tokens.palette.surface,
  fontSize: '0.8125rem',
  lineHeight: 1.6,
};

const inlineCodeSx = {
  px: 0.75,
  py: 0.25,
  borderRadius: '6px',
  fontSize: '0.8125rem',
  backgroundColor: tokens.palette.mutedSurface,
  color: tokens.palette.text,
};

function Step({ number, title, children }) {
  return (
    <Box sx={{ display: 'flex', gap: 1.5 }}>
      <Box
        aria-hidden="true"
        sx={{
          flexShrink: 0,
          width: 26,
          height: 26,
          mt: 0.25,
          borderRadius: '50%',
          display: 'grid',
          placeItems: 'center',
          fontWeight: 700,
          fontSize: '0.8125rem',
          color: tokens.palette.primary,
          backgroundColor: tokens.palette.softOrange,
          border: `1px solid ${tokens.palette.primary}`,
        }}
      >
        {number}
      </Box>
      <Box sx={{ minWidth: 0, flex: 1 }}>
        <Typography component="h3" sx={{ fontWeight: 600, fontSize: '0.9375rem', color: tokens.palette.text, mb: 0.5 }}>
          {title}
        </Typography>
        {children}
      </Box>
    </Box>
  );
}

export default function ApiUsageNote() {
  const [copied, setCopied] = useState(false);
  const origin = typeof window !== 'undefined' ? window.location.origin : '';
  const example = [
    `curl -X POST ${origin}/api/v1/oauth/token \\`,
    '  -d grant_type=client_credentials \\',
    '  -d client_id=YOUR_CLIENT_ID \\',
    '  -d client_secret=YOUR_CLIENT_SECRET \\',
    '  -d "scope=orders:read orders:write"',
  ].join('\n');

  const copyExample = async () => {
    try {
      await navigator.clipboard.writeText(example);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <Card
      component="section"
      aria-labelledby="api-usage-title"
      sx={{ mt: 3, p: { xs: 2, sm: 3 }, borderRadius: tokens.radius.card, border: `1px solid ${tokens.palette.border}` }}
    >
      <Typography id="api-usage-title" variant="h6" component="h2" sx={{ fontWeight: 700, color: tokens.palette.text, mb: 0.5 }}>
        Using your credentials
      </Typography>
      <Typography variant="body2" sx={{ color: tokens.palette.mutedText, mb: 2.5 }}>
        Orders are sent to SwiftDrop through the API only. Share these steps with your developer.
      </Typography>

      <Box sx={{ display: 'grid', gap: 2.5 }}>
        <Step number={1} title="Get an access token">
          <Typography variant="body2" sx={{ color: tokens.palette.mutedText, mb: 1.5 }}>
            Your system sends its client ID and secret to <strong>POST /api/v1/oauth/token</strong> and receives an access
            token. Replace the placeholders below with your own values.
          </Typography>
          <Box sx={{ position: 'relative' }}>
            <Box component="pre" tabIndex={0} aria-label="Example token request" sx={{ ...codeSx, pr: { sm: 14 } }}>
              <code>{example}</code>
            </Box>
            <Button
              size="small"
              onClick={copyExample}
              startIcon={copied ? <CheckOutlinedIcon fontSize="small" /> : <ContentCopyOutlinedIcon fontSize="small" />}
              aria-label="Copy example request"
              sx={{
                position: { xs: 'static', sm: 'absolute' },
                top: 8,
                right: 8,
                mt: { xs: 1, sm: 0 },
                height: 32,
                color: tokens.palette.surface,
                backgroundColor: tokens.palette.navyLight,
                '&:hover': { backgroundColor: tokens.palette.primary },
              }}
            >
              {copied ? 'Copied' : 'Copy'}
            </Button>
          </Box>
        </Step>

        <Step number={2} title="Send your orders">
          <Typography variant="body2" sx={{ color: tokens.palette.mutedText }}>
            Send orders to{' '}
            <Box component="code" sx={inlineCodeSx}>
              /api/v1/merchant/orders
            </Box>{' '}
            with the header{' '}
            <Box component="code" sx={inlineCodeSx}>
              Authorization: Bearer YOUR_ACCESS_TOKEN
            </Box>
            .
          </Typography>
        </Step>
      </Box>

      <Box
        component="ul"
        sx={{
          mt: 2.5,
          mb: 0,
          p: 2,
          pl: 4,
          borderRadius: tokens.radius.control,
          backgroundColor: tokens.palette.pageBg,
          border: `1px solid ${tokens.palette.border}`,
          color: tokens.palette.mutedText,
          fontSize: '0.875rem',
          '& li + li': { mt: 0.5 },
        }}
      >
        <li>
          An access token is valid for <strong>15 minutes</strong>. Request a new one when it expires.
        </li>
        <li>
          Ask only for the scopes you need: <code>orders:read</code> to view orders, <code>orders:write</code> to create
          them.
        </li>
        <li>Keep the client secret on your server. Never put it in a website, app or shared document.</li>
        <li>Credentials can only be created and revoked. If a secret is lost or leaked, revoke it and create a new one.</li>
      </Box>
    </Card>
  );
}
