import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, within, fireEvent } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { ThemeProvider } from '@mui/material/styles';
import { theme } from '../../theme/theme';
import { DashboardLayout } from '../DashboardLayout';
import { useAuth } from '../../context/AuthContext';
import { routeTable } from '../../routes/routeTable';

vi.setConfig({ testTimeout: 20000 });

vi.mock('../../context/AuthContext', () => ({
  useAuth: vi.fn(),
}));

function LocationDisplay() {
  const location = useLocation();
  return <div data-testid="current-path">{location.pathname}</div>;
}

function renderLayout(role, initialPath) {
  useAuth.mockReturnValue({
    user: { id: 'u-1', fullName: 'Test User', role },
    status: 'authenticated',
    logout: vi.fn(),
  });

  return render(
    <ThemeProvider theme={theme}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route element={<DashboardLayout />}>
            <Route path="*" element={<LocationDisplay />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </ThemeProvider>
  );
}

function getActiveNavLinks() {
  // Desktop + mobile drawers both render the nav in jsdom; check the permanent desktop drawer nav.
  const nav = screen.getAllByRole('navigation')[0];
  return within(nav)
    .getAllByRole('link')
    .filter((link) => link.getAttribute('aria-current') === 'page')
    .map((link) => link.textContent);
}

describe('DashboardLayout navigation highlighting and routes', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it.each([
    ['/customer/dashboard', ['Dashboard']],
    ['/deliveries/new', ['New Delivery']],
    ['/customer/parcels/new', ['New Delivery']],
    ['/deliveries', ['My Parcels']],
    ['/customer/parcels', ['My Parcels']],
    ['/deliveries/parcel-123', ['My Parcels']],
    ['/customer/parcels/parcel-123', ['My Parcels']],
  ])('highlights only the matching customer menu item on %s', (path, expected) => {
    renderLayout('CUSTOMER', path);
    expect(getActiveNavLinks()).toEqual(expected);
  });

  it.each([
    ['MERCHANT', '/merchant/dashboard', ['Dashboard']],
    ['MERCHANT', '/merchant/orders', ['Orders']],
    ['MERCHANT', '/merchant/orders/ord-1', ['Orders']],
    ['MERCHANT', '/merchant/credentials', ['Credentials']],
    ['MERCHANT', '/merchant/webhook', ['Webhooks']],
    ['COURIER', '/courier/deliveries', ['Deliveries']],
    ['ADMIN', '/admin/dashboard', ['Dashboard']],
    ['ADMIN', '/admin/dispatch', ['Dispatch']],
    ['ADMIN', '/admin/parcels/unassigned', ['Dispatch']],
    ['ADMIN', '/admin/parcels', ['Parcels']],
    ['ADMIN', '/admin/parcels/p-1', ['Parcels']],
    ['ADMIN', '/admin/couriers', ['Couriers']],
    ['ADMIN', '/admin/users', ['Users']],
    ['ADMIN', '/admin/merchants', ['Merchants']],
    ['ADMIN', '/admin/merchants/pending', ['Merchants']],
    ['ADMIN', '/admin/merchants/m-1', ['Merchants']],
    ['ADMIN', '/admin/zones', ['Zones']],
    ['ADMIN', '/admin/pricing', ['Pricing']],
    ['ADMIN', '/admin/reports', ['Reports']],
    ['ADMIN', '/admin/audit-logs', ['Audit logs']],
  ])('highlights only the active %s menu item on %s', (role, path, expected) => {
    renderLayout(role, path);
    expect(getActiveNavLinks()).toEqual(expected);
  });

  it('renders identical ordered ADMIN items (no duplicates) in desktop and mobile drawers', () => {
    renderLayout('ADMIN', '/admin/dashboard');
    const navs = screen.getAllByRole('navigation');
    const expectedLabels = [
      'Dashboard',
      'Dispatch',
      'Parcels',
      'Couriers',
      'Users',
      'Merchants',
      'Zones',
      'Pricing',
      'Reports',
      'Audit logs',
    ];
    expect(navs.length).toBeGreaterThanOrEqual(1);
    for (const nav of navs) {
      const links = within(nav).queryAllByRole('link');
      if (links.length > 0) {
        expect(links.map((link) => link.textContent)).toEqual(expectedLabels);
      }
    }
  });

  it.each([
    ['CUSTOMER', ['Dashboard', 'New Delivery', 'My Parcels']],
    ['MERCHANT', ['Dashboard', 'Orders', 'Credentials', 'Webhooks']],
    ['COURIER', ['Deliveries']],
    [
      'ADMIN',
      [
        'Dashboard',
        'Dispatch',
        'Parcels',
        'Couriers',
        'Users',
        'Merchants',
        'Zones',
        'Pricing',
        'Reports',
        'Audit logs',
      ],
    ],
  ])('navigates cleanly to registered routes for every %s menu item', (role, labels) => {
    const startPath = routeTable.find((r) => r.roles?.includes(role))?.path || '/';
    renderLayout(role, startPath);
    const nav = screen.getAllByRole('navigation')[0];
    const registeredPaths = new Set(routeTable.map((r) => r.path));

    for (const label of labels) {
      const link = within(nav).getByRole('link', { name: label });
      const target = link.getAttribute('href');
      expect(registeredPaths.has(target)).toBe(true);
      fireEvent.click(link);
      expect(screen.getByTestId('current-path')).toHaveTextContent(target);
      expect(getActiveNavLinks()).toEqual([label]);
    }
  });
});
