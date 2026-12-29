import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { KpiCard, StatusPill, formatCurrency } from '../components/UiBits';

describe('RetailIQ UI primitives', () => {
  it('formats USD currency safely including null values', () => {
    expect(formatCurrency(1234.5)).toBe('$1,234.50');
    expect(formatCurrency(null)).toBe('—');
    expect(formatCurrency(undefined)).toBe('—');
  });

  it('renders KPI card with subtitle and value', () => {
    render(<KpiCard title="Net Revenue" value="$4,200.00" subtitle="Today: $350.00" />);
    expect(screen.getByText('Net Revenue')).toBeInTheDocument();
    expect(screen.getByText('$4,200.00')).toBeInTheDocument();
    expect(screen.getByText('Today: $350.00')).toBeInTheDocument();
  });

  it('renders configuration_required status pill honestly', () => {
    render(<StatusPill status="configuration_required" />);
    expect(screen.getByText('configuration required')).toBeInTheDocument();
  });
});
