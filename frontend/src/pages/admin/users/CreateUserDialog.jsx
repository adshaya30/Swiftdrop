import React, { useEffect, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControl from '@mui/material/FormControl';
import FormHelperText from '@mui/material/FormHelperText';
import IconButton from '@mui/material/IconButton';
import InputLabel from '@mui/material/InputLabel';
import MenuItem from '@mui/material/MenuItem';
import Select from '@mui/material/Select';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ContentCopyOutlinedIcon from '@mui/icons-material/ContentCopyOutlined';
import DoneIcon from '@mui/icons-material/Done';
import * as adminUsersApi from '../../../api/adminUsers';
import { tokens } from '../../../theme/theme';
import { copyText } from '../../../utils/clipboard';

export const VEHICLE_TYPES = ['MOTORBIKE', 'THREE_WHEELER', 'VAN'];
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE_PATTERN = /^(?:\+94|94|0)[1-9][0-9]{8}$/;

const EMPTY_FORM = {
  fullName: '',
  email: '',
  phone: '',
  vehicleType: 'MOTORBIKE',
  vehicleNumber: '',
};

export function validateCreateUserForm(form, role) {
  const errs = {};
  const fullName = form.fullName.trim();
  const email = form.email.trim();
  const phone = form.phone.trim();
  const vehicleNumber = form.vehicleNumber.trim();

  if (!fullName) {
    errs.fullName = 'Full name is required';
  } else if (fullName.length < 2 || fullName.length > 100) {
    errs.fullName = 'Full name must be between 2 and 100 characters';
  }

  if (!email) {
    errs.email = 'Email is required';
  } else if (email.length > 254 || !EMAIL_PATTERN.test(email)) {
    errs.email = 'Enter a valid email address';
  }

  if (phone && !PHONE_PATTERN.test(phone.replace(/[\s\-().]/g, ''))) {
    errs.phone = 'Enter a valid Sri Lankan phone number (e.g. 0771234567 or +94771234567)';
  }

  if (role === 'COURIER') {
    if (!VEHICLE_TYPES.includes(form.vehicleType)) {
      errs.vehicleType = 'Select a vehicle type';
    }
    if (!vehicleNumber) {
      errs.vehicleNumber = 'Vehicle number is required';
    } else if (vehicleNumber.length > 20) {
      errs.vehicleNumber = 'Vehicle number must not exceed 20 characters';
    }
  }

  return errs;
}

export function extractApiFormError(err, fallback) {
  const fieldErrors = {};
  if (Array.isArray(err?.errors)) {
    err.errors.forEach((item) => {
      if (item?.field && item?.message) {
        fieldErrors[item.field] = item.message;
      }
    });
  }
  if (err?.code === 'EMAIL_ALREADY_REGISTERED' && !fieldErrors.email) {
    fieldErrors.email = err.detail || 'An account with this email address already exists.';
  }
  const detail = err?.detail || err?.message || fallback;
  return { fieldErrors, detail };
}

export function CreateUserDialog({ open, role = 'COURIER', onClose, onCreated }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setForm(EMPTY_FORM);
      setFieldErrors({});
      setSubmitError(null);
      setSubmitting(false);
    }
  }, [open, role]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setFieldErrors({});
    setSubmitError(null);

    const errs = validateCreateUserForm(form, role);
    if (Object.keys(errs).length > 0) {
      setFieldErrors(errs);
      return;
    }

    setSubmitting(true);
    try {
      const payload = {
        fullName: form.fullName.trim(),
        email: form.email.trim(),
        phone: form.phone.trim() || undefined,
        role,
        vehicleType: role === 'COURIER' ? form.vehicleType : undefined,
        vehicleNumber: role === 'COURIER' ? form.vehicleNumber.trim() : undefined,
      };
      const result = await adminUsersApi.createUser(payload);
      onCreated(result);
    } catch (err) {
      const parsed = extractApiFormError(err, 'Failed to create user.');
      setFieldErrors(parsed.fieldErrors);
      setSubmitError(parsed.detail);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onClose={() => !submitting && onClose()} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ fontWeight: 700 }}>
        Create New {role === 'COURIER' ? 'Courier' : 'Administrator'}
      </DialogTitle>
      <Box component="form" onSubmit={handleSubmit} noValidate>
        <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {submitError && (
            <Alert severity="error" role="alert" sx={{ borderRadius: tokens.radius.control }}>
              {submitError}
            </Alert>
          )}

          <TextField
            label="Full Name"
            required
            fullWidth
            value={form.fullName}
            onChange={(e) => setForm({ ...form, fullName: e.target.value })}
            error={Boolean(fieldErrors.fullName)}
            helperText={fieldErrors.fullName}
          />

          <TextField
            label="Email Address"
            type="email"
            required
            fullWidth
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
            error={Boolean(fieldErrors.email)}
            helperText={fieldErrors.email}
          />

          <TextField
            label="Phone Number"
            fullWidth
            placeholder="e.g. 0771234567"
            value={form.phone}
            onChange={(e) => setForm({ ...form, phone: e.target.value })}
            error={Boolean(fieldErrors.phone)}
            helperText={fieldErrors.phone}
          />

          {role === 'COURIER' && (
            <>
              <FormControl fullWidth error={Boolean(fieldErrors.vehicleType)}>
                <InputLabel id="create-vehicle-type-label">Vehicle Type</InputLabel>
                <Select
                  labelId="create-vehicle-type-label"
                  value={form.vehicleType}
                  label="Vehicle Type"
                  onChange={(e) => setForm({ ...form, vehicleType: e.target.value })}
                >
                  {VEHICLE_TYPES.map((vt) => (
                    <MenuItem key={vt} value={vt}>
                      {vt.replace('_', ' ')}
                    </MenuItem>
                  ))}
                </Select>
                {fieldErrors.vehicleType && <FormHelperText>{fieldErrors.vehicleType}</FormHelperText>}
              </FormControl>

              <TextField
                label="Vehicle Number"
                required
                fullWidth
                placeholder="e.g. WP-BBI-1234"
                value={form.vehicleNumber}
                onChange={(e) => setForm({ ...form, vehicleNumber: e.target.value })}
                error={Boolean(fieldErrors.vehicleNumber)}
                helperText={fieldErrors.vehicleNumber}
              />
            </>
          )}

          <Alert severity="info" role="note" sx={{ mt: 1, borderRadius: tokens.radius.control }}>
            A 16-character secure temporary password will be generated automatically and shown on the next screen.
          </Alert>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5 }}>
          <Button onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="contained"
            disabled={submitting}
            sx={{ backgroundColor: tokens.palette.primary, fontWeight: 600 }}
          >
            {submitting ? 'Creating...' : 'Create User'}
          </Button>
        </DialogActions>
      </Box>
    </Dialog>
  );
}

export function TempPasswordDialog({ tempPassword, onClose }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setCopied(false);
  }, [tempPassword]);

  const handleCopy = async () => {
    if (tempPassword && await copyText(tempPassword)) {
      setCopied(true);
    }
  };

  return (
    <Dialog open={Boolean(tempPassword)} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle sx={{ fontWeight: 700, color: tokens.palette.text }}>
        Temporary Password Generated
      </DialogTitle>
      <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
        <Alert severity="warning" sx={{ borderRadius: tokens.radius.control }}>
          Copy this temporary password now. For security, it will <strong>not be displayed again</strong>.
        </Alert>

        <Box
          sx={{
            p: 2,
            borderRadius: tokens.radius.control,
            backgroundColor: '#F1F5F9',
            border: `1px solid ${tokens.palette.border}`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <Typography variant="body1" sx={{ fontFamily: 'monospace', fontWeight: 700, fontSize: '1.1rem', letterSpacing: '0.05em' }}>
            {tempPassword}
          </Typography>
          <Tooltip title={copied ? 'Copied!' : 'Copy to clipboard'}>
            <IconButton onClick={handleCopy} aria-label="Copy temporary password" color={copied ? 'success' : 'primary'}>
              {copied ? <DoneIcon fontSize="small" /> : <ContentCopyOutlinedIcon fontSize="small" />}
            </IconButton>
          </Tooltip>
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5 }}>
        <Button
          variant="contained"
          fullWidth
          onClick={onClose}
          sx={{ backgroundColor: tokens.palette.primary, fontWeight: 600 }}
        >
          I Have Saved This Password
        </Button>
      </DialogActions>
    </Dialog>
  );
}
