import React, { useState } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import IconButton from '@mui/material/IconButton';
import LinearProgress from '@mui/material/LinearProgress';
import Paper from '@mui/material/Paper';
import Snackbar from '@mui/material/Snackbar';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TablePagination from '@mui/material/TablePagination';
import TableRow from '@mui/material/TableRow';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlinedIcon from '@mui/icons-material/AddOutlined';
import KeyOutlinedIcon from '@mui/icons-material/KeyOutlined';
import ContentCopyOutlinedIcon from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutlineOutlinedIcon from '@mui/icons-material/DeleteOutlineOutlined';
import { tokens } from '../../../theme/theme';
import PageHeader from '../../../components/PageHeader';
import LoadingState from '../../../components/LoadingState';
import EmptyState from '../../../components/EmptyState';
import ErrorState from '../../../components/ErrorState';
import { ConfirmDialog } from '../../../components/ConfirmDialog';
import { formatDateTime } from '../../../utils/format';
import { listCredentials, revokeCredential } from '../../../api/merchantAccount';
import CreateCredentialDialog from './CreateCredentialDialog';
import CredentialStatusChip from './CredentialStatusChip';
import ApiUsageNote from './ApiUsageNote';

/**
 * API credentials of the logged-in merchant (route /merchant/credentials). SRS v2.1 - FR-AUTH-018, UC-M03.
 * Credentials are only created and revoked (no rotate, and a secret is never shown again after creation).
 */

const MAX_ACTIVE = 2;
const PAGE_SIZE = 20;
const QUERY_KEY = ['merchant', 'credentials'];

const headCellSx = {
  fontWeight: 700,
  color: tokens.palette.navy,
  whiteSpace: 'nowrap',
  backgroundColor: tokens.palette.pageBg,
};

const STEPS = [
  {
    title: 'Create a credential',
    text: 'Give it a name that tells you which system or store will use it.',
  },
  {
    title: 'Save the client secret',
    text: 'The secret is shown only once. Store it safely on your server.',
  },
  {
    title: 'Connect your system',
    text: 'Your system uses the client ID and secret to get a token and send orders.',
  },
];

function GettingStarted() {
  return (
    <Box
      component="section"
      aria-labelledby="credentials-how-it-works"
      sx={{
        mb: 3,
        p: { xs: 2, sm: 2.5 },
        borderRadius: tokens.radius.card,
        border: `1px solid ${tokens.palette.border}`,
        backgroundColor: tokens.palette.softOrange,
      }}
    >
      <Typography
        id="credentials-how-it-works"
        component="h2"
        sx={{ fontWeight: 700, fontSize: '0.9375rem', color: tokens.palette.text, mb: 1.5 }}
      >
        How it works
      </Typography>
      <Box
        component="ol"
        sx={{
          m: 0,
          p: 0,
          listStyle: 'none',
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' },
          gap: 2,
        }}
      >
        {STEPS.map((step, index) => (
          <Box component="li" key={step.title} sx={{ display: 'flex', gap: 1.5, alignItems: 'flex-start' }}>
            <Box
              aria-hidden="true"
              sx={{
                flexShrink: 0,
                width: 28,
                height: 28,
                borderRadius: '50%',
                display: 'grid',
                placeItems: 'center',
                fontWeight: 700,
                fontSize: '0.8125rem',
                color: tokens.palette.surface,
                backgroundColor: tokens.palette.primary,
              }}
            >
              {index + 1}
            </Box>
            <Box>
              <Typography sx={{ fontWeight: 600, fontSize: '0.875rem', color: tokens.palette.text }}>
                {step.title}
              </Typography>
              <Typography variant="body2" sx={{ color: tokens.palette.mutedText }}>
                {step.text}
              </Typography>
            </Box>
          </Box>
        ))}
      </Box>
    </Box>
  );
}

function UsageMeter({ activeCount }) {
  const remaining = Math.max(MAX_ACTIVE - activeCount, 0);
  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: { xs: 'column', sm: 'row' },
        alignItems: { xs: 'flex-start', sm: 'center' },
        justifyContent: 'space-between',
        gap: 1.5,
        px: { xs: 2, sm: 2.5 },
        py: 2,
        borderBottom: `1px solid ${tokens.palette.border}`,
      }}
    >
      <Box>
        <Typography sx={{ fontWeight: 600, fontSize: '0.9375rem', color: tokens.palette.text }}>
          {activeCount} of {MAX_ACTIVE} active credentials in use
        </Typography>
        <Typography variant="body2" sx={{ color: tokens.palette.mutedText }}>
          {remaining > 0
            ? `You can create ${remaining} more.`
            : 'Revoke a credential you no longer need to free up a slot.'}
        </Typography>
      </Box>
      <LinearProgress
        variant="determinate"
        value={(Math.min(activeCount, MAX_ACTIVE) / MAX_ACTIVE) * 100}
        aria-label="Active credentials used"
        sx={{
          width: { xs: '100%', sm: 180 },
          height: 8,
          borderRadius: 4,
          backgroundColor: tokens.palette.mutedSurface,
          '& .MuiLinearProgress-bar': { backgroundColor: tokens.palette.primary, borderRadius: 4 },
        }}
      />
    </Box>
  );
}

export default function MerchantCredentialsPage() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(0);
  const [creating, setCreating] = useState(false);
  const [toRevoke, setToRevoke] = useState(null);
  const [revokeError, setRevokeError] = useState(null);
  const [copyNotice, setCopyNotice] = useState(null);

  const query = useQuery({
    queryKey: [...QUERY_KEY, page, PAGE_SIZE],
    queryFn: () => listCredentials({ page, size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });

  const revokeMutation = useMutation({
    mutationFn: (id) => revokeCredential(id),
    onSuccess: () => {
      setToRevoke(null);
      queryClient.invalidateQueries({ queryKey: QUERY_KEY });
    },
    onError: (err) => {
      setToRevoke(null);
      setRevokeError(err?.detail || 'The credential could not be revoked. Please try again.');
      queryClient.invalidateQueries({ queryKey: QUERY_KEY });
    },
  });

  const items = query.data?.items ?? [];
  const totalItems = query.data?.totalItems ?? 0;
  const activeCount = items.filter((credential) => credential.status === 'ACTIVE').length;
  // A hint only: the server is the authority and answers 409 CREDENTIAL_LIMIT_REACHED (handled in the dialog).
  const limitReached = activeCount >= MAX_ACTIVE;

  const copyClientId = async (clientId) => {
    try {
      await navigator.clipboard.writeText(clientId);
      setCopyNotice('Client ID copied to the clipboard.');
    } catch {
      setCopyNotice('Copying failed. Select the client ID and copy it manually.');
    }
  };

  const createButton = (
    <Button
      variant="contained"
      startIcon={<AddOutlinedIcon />}
      onClick={() => setCreating(true)}
      disabled={limitReached}
      aria-describedby={limitReached ? 'credential-limit-note' : undefined}
      sx={{
        backgroundColor: tokens.palette.primary,
        minHeight: tokens.controlHeight.standard,
        fontWeight: 600,
        '&:hover': { backgroundColor: tokens.palette.primaryHover },
      }}
    >
      Create credential
    </Button>
  );

  let content;
  if (query.isPending) {
    content = <LoadingState message="Loading your API credentials..." />;
  } else if (query.isError) {
    content = (
      <ErrorState
        title="Could not load your credentials"
        message={query.error?.detail || 'Please try again.'}
        onRetry={() => query.refetch()}
      />
    );
  } else if (items.length === 0 && page === 0) {
    content = (
      <EmptyState
        icon={KeyOutlinedIcon}
        title="No API credentials yet"
        description="Create your first credential to connect your store or system to SwiftDrop. It only takes a few seconds."
        actionLabel="Create credential"
        onAction={() => setCreating(true)}
      />
    );
  } else {
    content = (
      <Paper
        variant="outlined"
        sx={{ borderRadius: tokens.radius.card, borderColor: tokens.palette.border, overflow: 'hidden' }}
      >
        <UsageMeter activeCount={activeCount} />
        <TableContainer>
          <Table aria-label="API credentials" size="medium">
            <TableHead>
              <TableRow>
                <TableCell sx={headCellSx}>Label</TableCell>
                <TableCell sx={headCellSx}>Client ID</TableCell>
                <TableCell sx={headCellSx}>Status</TableCell>
                <TableCell sx={headCellSx}>Created</TableCell>
                <TableCell sx={headCellSx}>Last used</TableCell>
                <TableCell sx={headCellSx} align="right">
                  Actions
                </TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {items.map((credential) => {
                const isActive = credential.status === 'ACTIVE';
                const mutedSx = isActive ? undefined : { color: tokens.palette.mutedText };
                return (
                  <TableRow key={credential.id} hover>
                    <TableCell>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                        <Box
                          aria-hidden="true"
                          sx={{
                            flexShrink: 0,
                            width: 36,
                            height: 36,
                            borderRadius: tokens.radius.control,
                            display: 'grid',
                            placeItems: 'center',
                            backgroundColor: isActive ? tokens.palette.softOrange : tokens.palette.mutedSurface,
                            color: isActive ? tokens.palette.primary : tokens.palette.mutedText,
                          }}
                        >
                          <KeyOutlinedIcon fontSize="small" />
                        </Box>
                        <Typography variant="body2" sx={{ fontWeight: 600, color: tokens.palette.text, minWidth: 120, ...mutedSx }}>
                          {credential.label}
                        </Typography>
                      </Box>
                    </TableCell>
                    <TableCell>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                        <Box
                          component="code"
                          sx={{
                            fontSize: '0.8125rem',
                            whiteSpace: 'nowrap',
                            px: 1,
                            py: 0.5,
                            borderRadius: '6px',
                            backgroundColor: tokens.palette.mutedSurface,
                            color: tokens.palette.text,
                            ...mutedSx,
                          }}
                        >
                          {credential.clientId}
                        </Box>
                        <Tooltip title="Copy client ID">
                          <IconButton
                            size="small"
                            onClick={() => copyClientId(credential.clientId)}
                            aria-label={`Copy client ID of ${credential.label}`}
                          >
                            <ContentCopyOutlinedIcon sx={{ fontSize: '1rem' }} />
                          </IconButton>
                        </Tooltip>
                      </Box>
                    </TableCell>
                    <TableCell>
                      <CredentialStatusChip status={credential.status} />
                    </TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap', color: tokens.palette.mutedText }}>
                      {formatDateTime(credential.createdAt)}
                    </TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap', color: tokens.palette.mutedText }}>
                      {credential.lastUsedAt ? formatDateTime(credential.lastUsedAt) : 'Never'}
                    </TableCell>
                    <TableCell align="right">
                      {isActive ? (
                        <Button
                          size="small"
                          variant="outlined"
                          color="error"
                          startIcon={<DeleteOutlineOutlinedIcon fontSize="small" />}
                          onClick={() => {
                            setRevokeError(null);
                            setToRevoke(credential);
                          }}
                          aria-label={`Revoke credential ${credential.label}`}
                          sx={{ minHeight: 36, height: 36 }}
                        >
                          Revoke
                        </Button>
                      ) : (
                        <Typography component="span" variant="body2" sx={{ color: tokens.palette.mutedText }}>
                          No longer usable
                        </Typography>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
        {totalItems > PAGE_SIZE && (
          <TablePagination
            component="div"
            count={totalItems}
            page={page}
            rowsPerPage={PAGE_SIZE}
            rowsPerPageOptions={[PAGE_SIZE]}
            onPageChange={(_event, next) => setPage(next)}
          />
        )}
      </Paper>
    );
  }

  return (
    <Box>
      <PageHeader
        title="API credentials"
        subtitle="Connect your store or system to SwiftDrop so it can send orders automatically."
        action={createButton}
      />

      <GettingStarted />

      {limitReached && (
        <Alert id="credential-limit-note" severity="info" sx={{ mb: 2, borderRadius: tokens.radius.control }}>
          You have {MAX_ACTIVE} active credentials, which is the maximum. Revoke one to create another.
        </Alert>
      )}
      {revokeError && (
        <Alert severity="error" onClose={() => setRevokeError(null)} sx={{ mb: 2, borderRadius: tokens.radius.control }}>
          {revokeError}
        </Alert>
      )}

      {content}

      <ApiUsageNote />

      <CreateCredentialDialog open={creating} onClose={() => setCreating(false)} />

      <ConfirmDialog
        open={Boolean(toRevoke)}
        title="Revoke this credential?"
        message={
          toRevoke
            ? `"${toRevoke.label}" (${toRevoke.clientId}) will stop working immediately: systems that use it can no longer obtain access tokens. Tokens already issued stay valid until they expire (at most 15 minutes). This cannot be undone.`
            : ''
        }
        confirmText="Revoke credential"
        isDestructive
        loading={revokeMutation.isPending}
        onConfirm={() => revokeMutation.mutate(toRevoke.id)}
        onCancel={() => setToRevoke(null)}
      />

      <Snackbar
        open={Boolean(copyNotice)}
        autoHideDuration={3000}
        onClose={() => setCopyNotice(null)}
        message={copyNotice}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      />
    </Box>
  );
}
