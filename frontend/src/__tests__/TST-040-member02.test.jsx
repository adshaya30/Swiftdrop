import { describe, it, expect, vi, beforeEach } from 'vitest';
import React from 'react';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { BrowserRouter, MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import * as profileApi from '../api/profile';
import * as adminUsersApi from '../api/adminUsers';
import * as authApi from '../api/auth';
import ProfilePage from '../pages/auth/profile/index.jsx';
import ChangePasswordPage from '../pages/auth/changePassword/index.jsx';
import AdminUsersPage from '../pages/admin/users/index.jsx';
import AuthCallbackPage from '../pages/auth/callback/index.jsx';

// Mock API modules
vi.mock('../api/profile');
vi.mock('../api/adminUsers');
vi.mock('../api/auth', () => ({
  refresh: vi.fn().mockResolvedValue({
    accessToken: 'mock-token',
    user: { id: 'user-1', fullName: 'Kasun Perera', role: 'CUSTOMER' },
  }),
  login: vi.fn(),
  logout: vi.fn().mockResolvedValue(),
  getAuthConfig: vi.fn().mockResolvedValue({ googleEnabled: true }),
}));

function LocationEcho() {
  const loc = useLocation();
  return <div data-testid="location-echo">{`${loc.pathname}${loc.search}`}</div>;
}

function renderWithProviders(ui) {
  return render(
    <BrowserRouter>
      <AuthProvider>{ui}</AuthProvider>
    </BrowserRouter>
  );
}

describe('TST-040 Member #2 Frontend Pages & Flows', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  describe('TST-040 OAuth Callback Page', () => {
    it('restores session and redirects to customer dashboard on success', async () => {
      render(
        <MemoryRouter initialEntries={['/auth/callback']}>
          <AuthProvider>
            <Routes>
              <Route path="/auth/callback" element={<AuthCallbackPage />} />
              <Route path="*" element={<LocationEcho />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      );
      await waitFor(() => {
        expect(screen.getByTestId('location-echo')).toHaveTextContent('/customer/dashboard');
      });
    });

    it('redirects to login with google_failed when session restore fails', async () => {
      authApi.refresh.mockRejectedValueOnce(new Error('No refresh cookie')).mockRejectedValueOnce(new Error('No refresh cookie'));
      render(
        <MemoryRouter initialEntries={['/auth/callback']}>
          <AuthProvider>
            <Routes>
              <Route path="/auth/callback" element={<AuthCallbackPage />} />
              <Route path="*" element={<LocationEcho />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      );
      await waitFor(() => {
        expect(screen.getByTestId('location-echo')).toHaveTextContent('/login?error=google_failed');
      });
    });
  });

  describe('TST-040 Profile Page', () => {
    it('renders profile data and handles edit mode', async () => {
      profileApi.getMe.mockResolvedValueOnce({
        id: 'u-1',
        fullName: 'Kasun Perera',
        email: 'kasun@example.lk',
        phone: '+94771234567',
        role: 'CUSTOMER',
        authProvider: 'LOCAL',
        createdAt: '2026-11-01T10:00:00Z',
      });

      renderWithProviders(<ProfilePage />);

      await waitFor(() => {
        expect(screen.getByText('Kasun Perera')).toBeInTheDocument();
        expect(screen.getByText('kasun@example.lk')).toBeInTheDocument();
      });

      const editBtn = screen.getByRole('button', { name: /Edit Profile/i });
      fireEvent.click(editBtn);

      expect(screen.getByDisplayValue('Kasun Perera')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Save Changes/i })).toBeInTheDocument();
    });
  });

  describe('TST-040 Change Password Page', () => {
    it('validates live checklist requirements', async () => {
      profileApi.getMe.mockResolvedValueOnce({
        email: 'kasun@example.lk',
      });

      renderWithProviders(<ChangePasswordPage />);

      expect(screen.getByPlaceholderText('Enter current password')).toBeInTheDocument();
      expect(screen.getByPlaceholderText('At least 8 characters with upper, lower, digit & special')).toBeInTheDocument();
      expect(screen.getByPlaceholderText('Re-enter new password')).toBeInTheDocument();

      // Requirements checklist rendered
      expect(screen.getByText(/8 to 64 characters/i)).toBeInTheDocument();
      expect(screen.getByText(/At least 1 uppercase/i)).toBeInTheDocument();
      expect(screen.getByText(/At least 1 lowercase/i)).toBeInTheDocument();
      expect(screen.getByText(/At least 1 number/i)).toBeInTheDocument();
      expect(screen.getByText(/At least 1 special character/i)).toBeInTheDocument();
      expect(screen.getByText(/Different from current/i)).toBeInTheDocument();
      expect(screen.getByText(/No email address in password/i)).toBeInTheDocument();
      expect(screen.getByText(/Passwords match/i)).toBeInTheDocument();
    });
  });

  describe('TST-040 Admin Users Page', () => {
    it('renders user table with filters and loads user list', async () => {
      adminUsersApi.getUsers.mockResolvedValueOnce({
        content: [
          {
            id: 'u-10',
            fullName: 'Kamal Perera',
            email: 'kamal@example.lk',
            role: 'COURIER',
            status: 'ACTIVE',
            phone: '+94771234567',
            courierProfile: {
              vehicleType: 'MOTORBIKE',
              vehicleNumber: 'WP-BBI-1234',
            },
            createdAt: '2026-11-01T12:00:00Z',
          },
        ],
        totalElements: 1,
      });

      renderWithProviders(<AdminUsersPage />);

      await waitFor(() => {
        expect(screen.getByText('Kamal Perera')).toBeInTheDocument();
        expect(screen.getByText('kamal@example.lk')).toBeInTheDocument();
        expect(screen.getByText(/WP-BBI-1234/i)).toBeInTheDocument();
      });

      expect(screen.getByRole('button', { name: /Add Courier/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Add Admin/i })).toBeInTheDocument();
    });

    it('renders clear Active/Deactivated status chips and action labels matching what each toggle will do', async () => {
      adminUsersApi.getUsers.mockResolvedValueOnce({
        content: [
          {
            id: 'u-active',
            fullName: 'Active Courier',
            email: 'active@example.lk',
            role: 'COURIER',
            status: 'ACTIVE',
            phone: '+94771234567',
            createdAt: '2026-11-01T12:00:00Z',
          },
          {
            id: 'u-inactive',
            fullName: 'Inactive Courier',
            email: 'inactive@example.lk',
            role: 'COURIER',
            status: 'DEACTIVATED',
            phone: '+94771234568',
            createdAt: '2026-11-01T12:00:00Z',
          },
        ],
        totalElements: 2,
      });

      renderWithProviders(<AdminUsersPage />);

      const table = await screen.findByRole('table');
      const rows = within(table).getAllByRole('row');
      expect(within(rows[1]).getByText('Active')).toBeInTheDocument();
      expect(within(rows[1]).getByRole('button', { name: 'Deactivate Active Courier' })).toHaveTextContent('Deactivate');
      expect(within(rows[2]).getByText('Deactivated')).toBeInTheDocument();
      expect(within(rows[2]).getByRole('button', { name: 'Activate Inactive Courier' })).toHaveTextContent('Activate');
      expect(within(table).queryByText('Activated')).toBeNull();
    });

    it('opens Add Courier dialog, shows API errors inside the dialog, and displays temporary password once on success', async () => {
      adminUsersApi.getUsers.mockResolvedValue({
        content: [],
        totalElements: 0,
      });
      adminUsersApi.createUser
        .mockRejectedValueOnce({
          status: 409,
          code: 'EMAIL_ALREADY_REGISTERED',
          detail: 'An account with this email address already exists.',
        })
        .mockResolvedValueOnce({
          user: { id: 'c-1', fullName: 'Sunil Courier', email: 'sunil@swiftdrop.lk', role: 'COURIER', status: 'ACTIVE' },
          temporaryPassword: 'TempPass!2345678',
        });

      renderWithProviders(<AdminUsersPage />);

      const addCourierBtn = await screen.findByRole('button', { name: /Add Courier/i });
      fireEvent.click(addCourierBtn);

      const dialog = within(await screen.findByRole('dialog'));
      expect(dialog.getByText(/Create New Courier/i)).toBeInTheDocument();

      fireEvent.change(dialog.getByLabelText(/Full Name/i), { target: { value: 'Sunil Courier' } });
      fireEvent.change(dialog.getByLabelText(/Email Address/i), { target: { value: 'sunil@swiftdrop.lk' } });
      fireEvent.change(dialog.getByLabelText(/Vehicle Number/i), { target: { value: 'WP-BA-1234' } });
      fireEvent.click(dialog.getByRole('button', { name: 'Create User' }));

      expect(await dialog.findByRole('alert')).toHaveTextContent('An account with this email address already exists.');

      fireEvent.click(dialog.getByRole('button', { name: 'Create User' }));
      expect(await screen.findByText('Temporary Password Generated')).toBeInTheDocument();
      expect(screen.getByText('TempPass!2345678')).toBeInTheDocument();
    });
  });
});
