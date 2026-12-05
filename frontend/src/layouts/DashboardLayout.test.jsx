import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuth } from '../context/AuthContext';
import { routeTable } from '../routes/routeTable';
import AppRouter from '../routes/Router';
import DashboardLayout from './DashboardLayout';

vi.mock('../context/AuthContext', () => ({ useAuth: vi.fn() }));
vi.mock('../pages/auth/changePassword/index.jsx', () => ({
  default: () => <h1>Change Password</h1>,
}));

const adminLinks = [
  ['Reports', '/admin/reports'],
  ['Zones', '/admin/zones'],
  ['Pricing', '/admin/pricing'],
  ['Audit Logs', '/admin/audit-logs'],
];

function CurrentRoute() {
  return <output aria-label="Current route">{useLocation().pathname}</output>;
}

function renderLayout(path = '/admin/dashboard') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<DashboardLayout />}>
          <Route path="*" element={<CurrentRoute />} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

describe('Admin dashboard navigation', () => {
  beforeEach(() => {
    vi.mocked(useAuth).mockReturnValue({
      user: { role: 'ADMIN' },
      status: 'authenticated',
      logout: vi.fn(),
    });
  });

  it.each(adminLinks)('links %s to its registered admin-only route', (label, path) => {
    expect(routeTable.find((route) => route.path === path)?.roles).toEqual(['ADMIN']);
    renderLayout();
    const link = screen.getByRole('link', { name: label, exact: true });
    expect(link).toHaveAttribute('href', path);
    fireEvent.click(link);
    expect(screen.getByLabelText('Current route')).toHaveTextContent(path);
  });

  it('keeps existing admin destinations', () => {
    renderLayout();
    for (const [label, path] of [
      ['Dashboard', '/admin/dashboard'],
      ['Users', '/admin/users'],
      ['Merchants', '/admin/merchants'],
      ['Parcels', '/admin/parcels'],
    ]) {
      expect(screen.getByRole('link', { name: label, exact: true })).toHaveAttribute('href', path);
    }
  });

  it.each([
    ['customer', { role: 'CUSTOMER' }, 'authenticated', '/customer/dashboard', 'Dashboard', '/customer/dashboard'],
    ['merchant', { role: 'MERCHANT' }, 'authenticated', '/merchant/dashboard', 'Orders', '/merchant/orders'],
    ['courier', { role: 'COURIER' }, 'authenticated', '/courier/deliveries', 'Deliveries', '/courier/deliveries'],
    ['anonymous', null, 'unauthenticated', '/login', 'Dashboard', '/customer/dashboard'],
  ])('hides management links for %s', (_, user, status, start, existingLabel, existingPath) => {
    vi.mocked(useAuth).mockReturnValue({ user, status, logout: vi.fn() });
    renderLayout(start);
    for (const [label] of adminLinks) {
      expect(screen.queryByRole('link', { name: label, exact: true })).not.toBeInTheDocument();
    }
    expect(screen.getByRole('link', { name: existingLabel, exact: true })).toHaveAttribute('href', existingPath);
  });

  it.each(adminLinks)('redirects an admin who still needs to change their password from %s', async (label, path) => {
    vi.mocked(useAuth).mockReturnValue({
      user: { role: 'ADMIN', mustChangePassword: true },
      status: 'authenticated',
      logout: vi.fn(),
    });
    render(
      <MemoryRouter initialEntries={[path]}>
        <AppRouter />
        <CurrentRoute />
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Change Password' })).toBeVisible();
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/change-password');
    fireEvent.click(screen.getByRole('link', { name: label, exact: true }));
    expect(await screen.findByRole('heading', { name: 'Change Password' })).toBeVisible();
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/change-password');
  });
});
