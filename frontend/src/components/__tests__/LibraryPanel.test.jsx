import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react';
import LibraryPanel from '../LibraryPanel';
import { api } from '../../utils/api';
import { addDays, dayKey } from '../../utils/today';

vi.mock('../../utils/api', () => ({
  api: {
    getMaterials: vi.fn(),
    getHabits: vi.fn(),
    createMaterial: vi.fn(),
    updateMaterial: vi.fn(),
    deleteMaterial: vi.fn(),
    createMaterialHabit: vi.fn(),
    linkMaterialHabit: vi.fn(),
    unlinkMaterialHabit: vi.fn(),
    uploadMaterialCover: vi.fn(),
    fetchAttachmentBlob: vi.fn(),
  },
}));

const material = (over = {}) => ({
  id: 1,
  title: 'The Long Book',
  kind: 'book',
  author: 'A Writer',
  unit: 'pages',
  total: 320,
  opening: 0,
  done: 218,
  remaining: 102,
  percent: 68,
  finished: false,
  archived: false,
  habit: null,
  cover_url: null,
  created_at: '2026-01-01T00:00:00Z',
  ...over,
});

const habit = (over = {}) => ({
  id: 10,
  name: 'Read before bed',
  goal: 10,
  unit: 'pages',
  ...over,
});

// The habits list is the app's and arrives as a prop. The panel used to
// fetch its own, which is why a habit made here did not reach the habits
// screen until the browser was reloaded.
async function mount(materials, habits = [], onRefreshHabits = () => {}) {
  api.getMaterials.mockResolvedValue(materials);
  await act(async () => {
    render(<LibraryPanel habits={habits} onRefreshHabits={onRefreshHabits} />);
  });
  return screen.findByTestId('library-panel');
}

beforeEach(() => {
  vi.clearAllMocks();
  api.getMaterials.mockResolvedValue([]);
  api.getHabits.mockResolvedValue([]);
  api.fetchAttachmentBlob.mockResolvedValue('blob:cover');
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('what a card says about progress', () => {
  it('shows neither a percentage nor a bar when the length is unknown', async () => {
    await mount([material({ total: null, done: 218, remaining: null, percent: null })]);
    const card = await screen.findByTestId('material-1');

    expect(within(card).getByText('218 pages')).toBeInTheDocument();
    expect(within(card).queryByText('of')).toBeNull();
    expect(within(card).queryByRole('progressbar')).toBeNull();
    expect(within(card).queryByText(/%/)).toBeNull();
  });

  it('shows the real done count past the total while the bar sits at 100%', async () => {
    await mount([material({
      done: 400, total: 320, percent: 100, remaining: 0, finished: true,
    })]);
    const card = await screen.findByTestId('material-1');

    expect(within(card).getByText('400 of 320 pages')).toBeInTheDocument();
    const bar = within(card).getByRole('progressbar');
    expect(bar.getAttribute('aria-valuenow')).toBe('100');
    expect(within(card).getByText('100%')).toBeInTheDocument();
    expect(bar.firstChild).toHaveStyle({ width: '100%' });
  });
});

describe('a finished material', () => {
  it('stays in the grid, marked finished, and offers no link control', async () => {
    await mount([material({
      done: 320, total: 320, percent: 100, remaining: 0, finished: true,
    })]);
    const card = await screen.findByTestId('material-1');

    expect(within(card).getByTestId('material-finished-1')).toHaveTextContent(/finished/i);
    expect(within(card).queryByRole('button', { name: /link a habit/i })).toBeNull();
    expect(within(card).queryByTestId('material-link-1')).toBeNull();
  });
});

describe('linking a habit', () => {
  it('excludes habits whose unit does not match or that have no goal', async () => {
    await mount([material({ done: 0, percent: 0 })], [
      habit({ id: 10, name: 'Pages habit', goal: 10, unit: 'Pages' }),
      habit({ id: 11, name: 'Running habit', goal: 5, unit: 'km' }),
      habit({ id: 12, name: 'Tick habit', goal: null, unit: 'pages' }),
    ]);

    const card = await screen.findByTestId('material-1');
    fireEvent.click(within(card).getByTestId('material-link-1'));
    fireEvent.click(await screen.findByRole('button', {
      name: /choose a habit for the long book/i,
    }));

    expect(await screen.findByRole('option', { name: 'Pages habit' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'Running habit' })).toBeNull();
    expect(screen.queryByRole('option', { name: 'Tick habit' })).toBeNull();
  });

  it('surfaces the server sentence if linking is refused', async () => {
    api.linkMaterialHabit.mockRejectedValue(new Error(
      "'Read before bed' is already working through 'Another Book'. Unlink it first.",
    ));
    await mount([material({ done: 0, percent: 0 })], [habit()]);

    const card = await screen.findByTestId('material-1');
    fireEvent.click(within(card).getByTestId('material-link-1'));
    fireEvent.click(await screen.findByRole('button', {
      name: /choose a habit for the long book/i,
    }));
    fireEvent.click(await screen.findByRole('option', { name: 'Read before bed' }));
    fireEvent.click(within(card).getByTestId('material-link-save-1'));

    expect(await within(card).findByTestId('material-link-error-1')).toHaveTextContent(
      "'Read before bed' is already working through 'Another Book'. Unlink it first.",
    );
  });
});

describe('deleting', () => {
  it('confirms first and shows the server 400 sentence without retrying', async () => {
    const refusal = "'Read before bed' is still pointed at this. Unlink it first, then delete.";
    api.deleteMaterial.mockRejectedValue(new Error(refusal));
    await mount([material({ habit: habit({ id: 10 }) })]);

    const card = await screen.findByTestId('material-1');
    fireEvent.click(within(card).getByTestId('material-edit-1'));
    const dialog = await screen.findByTestId('material-dialog');

    fireEvent.click(within(dialog).getByTestId('material-delete'));
    expect(within(dialog).getByTestId('material-delete-confirm')).toBeInTheDocument();
    expect(api.deleteMaterial).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByTestId('material-delete-yes'));

    expect(await within(dialog).findByTestId('material-dialog-error')).toHaveTextContent(refusal);
    expect(api.deleteMaterial).toHaveBeenCalledTimes(1);
    expect(api.deleteMaterial).toHaveBeenCalledWith(1);
  });
});

describe('the one rule', () => {
  it('has no control anywhere that sets progress directly', async () => {
    await mount([material({ done: 218, total: 320, percent: 68 })]);
    const card = await screen.findByTestId('material-1');

    // The card itself holds no inputs at all: the only way it moves is the
    // linked habit.
    expect(card.querySelectorAll('input, textarea, select')).toHaveLength(0);

    fireEvent.click(within(card).getByTestId('material-edit-1'));
    const dialog = await screen.findByTestId('material-dialog');

    // The edit form asks what the material IS (title, kind, author, unit,
    // length, opening), never how far through it is today.
    expect(within(dialog).queryByLabelText(/done|progress|read so far|current/i)).toBeNull();
    const values = Array.from(dialog.querySelectorAll('input')).map((i) => i.value);
    expect(values).not.toContain('218');
  });
});

describe('making a habit from the library', () => {
  it('offers to make one, not only to link one', async () => {
    // The dead end this replaces: "add a goal in pages to one first", on
    // the screen where you cannot do that.
    api.getMaterials.mockResolvedValue([
      material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null }),
    ]);
    render(<LibraryPanel habits={[]} onRefreshHabits={() => {}} />);
    expect(await screen.findByTestId('material-make-habit-7')).toBeInTheDocument();
  });

  it('sends one call carrying no unit of its own', async () => {
    api.getMaterials.mockResolvedValue([
      material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null }),
    ]);
    api.createMaterialHabit.mockResolvedValue({});
    render(<LibraryPanel habits={[]} onRefreshHabits={() => {}} />);

    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    fireEvent.change(screen.getByLabelText('How many pages each time'),
                     { target: { value: '10' } });
    fireEvent.click(screen.getByTestId('material-make-save-7'));

    await waitFor(() => expect(api.createMaterialHabit).toHaveBeenCalled());
    const [id, body] = api.createMaterialHabit.mock.calls[0];
    expect(id).toBe(7);
    expect(body.goal).toBe(10);
    // The unit is the material's. Sending one is how the two disagree.
    expect(body).not.toHaveProperty('unit');
    expect(api.linkMaterialHabit).not.toHaveBeenCalled();
  });

  // The bug this closes: the library had a form of its own with three
  // fields. A habit made from a book arrived with no step and no entry
  // mode, so one tap logged the whole goal — 19 pages at a press, and no
  // way to enter the ten actually read.
  it('asks everything the habits screen asks', async () => {
    await mount([material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null })]);
    fireEvent.click(await screen.findByTestId('material-make-habit-7'));

    expect(screen.getByLabelText(/trigger/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/on a bad day/i)).toBeInTheDocument();
    expect(screen.getByTestId('material-habit-step')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Type it' }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('button', { name: 'All at once' }).length).toBeGreaterThan(0);
    expect(screen.getByLabelText(/notes/i)).toBeInTheDocument();
  });

  it('carries the step and the entry mode it was given', async () => {
    api.createMaterialHabit.mockResolvedValue({});
    await mount([material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null })]);

    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    fireEvent.change(screen.getByTestId('material-habit-goal'), { target: { value: '10' } });
    fireEvent.change(screen.getByTestId('material-habit-step'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText(/trigger/i), { target: { value: 'After fajr' } });
    fireEvent.click(screen.getByTestId('material-make-save-7'));

    await waitFor(() => expect(api.createMaterialHabit).toHaveBeenCalled());
    const [, body] = api.createMaterialHabit.mock.calls[0];
    expect(body.step).toBe(1);
    expect(body.entry_mode).toBe('auto');
    expect(body.cue).toBe('After fajr');
  });

  it('can end after a number of days, like any habit', async () => {
    api.createMaterialHabit.mockResolvedValue({});
    await mount([material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null })]);
    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    fireEvent.change(screen.getByTestId('material-habit-goal'), { target: { value: '10' } });
    fireEvent.click(screen.getByRole('button', { name: 'For days' }));
    expect(screen.getByTestId('material-make-save-7')).toBeDisabled();
    fireEvent.change(screen.getByLabelText('For how many days'), { target: { value: '15' } });
    fireEvent.click(screen.getByTestId('material-make-save-7'));
    await waitFor(() => expect(api.createMaterialHabit).toHaveBeenCalled());
    expect(api.createMaterialHabit.mock.calls[0][1].target_date).toBe(dayKey(addDays(new Date(), 14)));
  });

  // 'auto' is the default, so a test that only ever sends the default
  // cannot tell the entry mode being carried from it being hard-coded.
  it('carries an entry mode that is not the default', async () => {
    api.createMaterialHabit.mockResolvedValue({});
    await mount([material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null })]);

    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    fireEvent.change(screen.getByTestId('material-habit-goal'), { target: { value: '10' } });
    fireEvent.click(screen.getByRole('button', { name: 'Type it' }));
    fireEvent.click(screen.getByTestId('material-make-save-7'));

    await waitFor(() => expect(api.createMaterialHabit).toHaveBeenCalled());
    expect(api.createMaterialHabit.mock.calls[0][1].entry_mode).toBe('manual');
  });

  // The bug: the habit was made, and the habits screen did not know until
  // the browser was reloaded. The panel holds no habits of its own, so the
  // app's list has to be told.
  it('tells the app to refresh its habits', async () => {
    const refresh = vi.fn().mockResolvedValue(undefined);
    api.createMaterialHabit.mockResolvedValue({});
    await mount([material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null })], [], refresh);
    refresh.mockClear();

    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    fireEvent.change(screen.getByTestId('material-habit-goal'), { target: { value: '10' } });
    fireEvent.click(screen.getByTestId('material-make-save-7'));

    await waitFor(() => expect(refresh).toHaveBeenCalled());
  });

  // Counting is not a choice here: a book is pages whatever anyone ticks.
  it('never offers to make it a tick', async () => {
    await mount([material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null })]);
    fireEvent.click(await screen.findByTestId('material-make-habit-7'));

    expect(screen.queryByTestId('material-habit-counts')).toBeNull();
    expect(screen.queryByTestId('material-habit-unit')).toBeNull();
    expect(screen.getByTestId('material-habit-unit-fixed')).toHaveTextContent('pages');
  });

  it('will not make one without a name and an amount', async () => {
    api.getMaterials.mockResolvedValue([
      material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null }),
    ]);
    render(<LibraryPanel habits={[]} onRefreshHabits={() => {}} />);
    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    // Name is pre-filled; the amount is not, and 0 pages a day is not a goal.
    expect(screen.getByTestId('material-make-save-7')).toBeDisabled();
  });

  it('shows the server sentence when it refuses', async () => {
    api.getMaterials.mockResolvedValue([
      material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null }),
    ]);
    api.createMaterialHabit.mockRejectedValue(
      new Error("'Nightfall' is finished. Nothing left to work through."));
    render(<LibraryPanel habits={[]} onRefreshHabits={() => {}} />);

    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    fireEvent.change(screen.getByLabelText('How many pages each time'),
                     { target: { value: '10' } });
    fireEvent.click(screen.getByTestId('material-make-save-7'));

    expect(await screen.findByRole('alert')).toHaveTextContent('is finished');
  });

  it('does not offer linking when nothing counts the same unit', async () => {
    api.getMaterials.mockResolvedValue([
      material({ id: 7, title: 'Nightfall', unit: 'pages', habit: null }),
    ]);
    render(<LibraryPanel habits={[{ id: 1, name: 'Run', goal: 5, unit: 'km' }]}
                         onRefreshHabits={() => {}} />);
    await screen.findByTestId('material-make-habit-7');
    expect(screen.queryByTestId('material-link-7')).not.toBeInTheDocument();
  });
});

describe('the suggested habit name', () => {
  const nameFor = async (unit, title) => {
    api.getMaterials.mockResolvedValue([
      material({ id: 7, title, unit, habit: null }),
    ]);
    const view = render(<LibraryPanel habits={[]} onRefreshHabits={() => {}} />);
    fireEvent.click(await screen.findByTestId('material-make-habit-7'));
    const value = screen.getByLabelText('Habit name').value;
    view.unmount();
    return value;
  };

  it('matches what you actually do with the thing', async () => {
    // "Read Malware analysis" is what naming the verb after the commonest
    // case produces, and it is wrong on a course.
    expect(await nameFor('pages', 'Nightfall')).toBe('Read Nightfall');
    expect(await nameFor('videos', 'Malware analysis')).toBe('Watch Malware analysis');
    expect(await nameFor('labs', 'Offensive Security')).toBe('Do Offensive Security');
    expect(await nameFor('challenges', '100 CTFs')).toBe('Solve 100 CTFs');
  });

  it('guesses no verb for a unit it does not know', async () => {
    // The title alone is never wrong; an invented verb can be.
    expect(await nameFor('kata', 'Aikido')).toBe('Aikido');
  });
});
