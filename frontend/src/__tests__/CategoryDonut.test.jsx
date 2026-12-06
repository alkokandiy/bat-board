import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import CategoryDonut, { sliceUp, SLICE_COLOURS, OTHER_COLOUR } from '../components/CategoryDonut';

const cat = (id, name, amount) => ({
  category_id: id, name, icon: null, amount_minor: amount, count: 1,
  share: 0, children: [],
});

describe('the ring', () => {
  it('folds everything past the sixth into one named Other', () => {
    // Fourteen wedges is a colour-matching puzzle, not a chart: nobody can
    // rank slices of a few percent, and the hues stop being tellable apart.
    const rows = Array.from({ length: 10 }, (_, i) => cat(i + 1, `C${i + 1}`, (10 - i) * 1000));
    const slices = sliceUp(rows);
    expect(slices).toHaveLength(7);
    expect(slices[6].name).toBe('Other (4)');
    expect(slices[6].colour).toBe(OTHER_COLOUR);
  });

  it('counts the folded rows rather than dropping them', () => {
    const rows = Array.from({ length: 8 }, (_, i) => cat(i + 1, `C${i + 1}`, 1000));
    const slices = sliceUp(rows);
    expect(slices[6].amount_minor).toBe(2000);
    expect(slices.reduce((t, s) => t + s.amount_minor, 0)).toBe(8000);
  });

  it('ranks by size, so the biggest slice takes the first colour', () => {
    const slices = sliceUp([cat(1, 'Small', 100), cat(2, 'Big', 900)]);
    expect(slices[0].name).toBe('Big');
    expect(slices[0].colour).toBe(SLICE_COLOURS[0]);
  });

  it('puts the total in the hole, where the eye already is', () => {
    render(<CategoryDonut categories={[cat(1, 'Food', 50000)]}
                          total={50000} currency="UZS" label="Spent" />);
    expect(screen.getByTestId('finance-donut')).toBeTruthy();
    expect(screen.getByText('500,00')).toBeTruthy();
    expect(screen.getByText('Spent')).toBeTruthy();
  });

  it('names every wedge, so identity never rests on colour alone', () => {
    render(<CategoryDonut categories={[cat(1, 'Food', 750), cat(2, 'Taxi', 250)]}
                          total={1000} currency="UZS" label="Spent" />);
    const chart = screen.getByRole('img');
    expect(chart.getAttribute('aria-label')).toContain('Food 75%');
    expect(chart.getAttribute('aria-label')).toContain('Taxi 25%');
  });

  it('draws nothing at all rather than an empty ring', () => {
    const { container } = render(
      <CategoryDonut categories={[]} total={0} currency="UZS" label="Spent" />);
    expect(container.firstChild).toBeNull();
  });

  it('gives each wedge its share of the circle', () => {
    render(<CategoryDonut categories={[cat(1, 'Food', 750), cat(2, 'Taxi', 250)]}
                          total={1000} currency="UZS" label="Spent" />);
    const circumference = 2 * Math.PI * 66;
    const [len] = screen.getByTestId('finance-donut-slice-1')
      .getAttribute('stroke-dasharray').split(' ').map(Number);
    // Three quarters of the ring, less the gap that keeps two fills from
    // reading as one shape.
    expect(len).toBeCloseTo(circumference * 0.75 - 3, 5);
  });
});
