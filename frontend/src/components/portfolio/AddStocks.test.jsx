import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import apiClient from '../../api/client';
import AddStocks from './AddStocks';

vi.mock('../../api/client', () => ({ default: { get: vi.fn(), post: vi.fn() } }));
// Not needed here, and it loads the whole of MUI
vi.mock('./AssetSearchField', () => ({ default: () => null }));

let root;
let container;

const pick = (label) =>
  act(async () => {
    const option = [...container.querySelectorAll('label')].find((l) => l.textContent === label);
    option.click();
  });

beforeEach(async () => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  await act(async () =>
    root.render(
      <MemoryRouter>
        <AddStocks />
      </MemoryRouter>
    )
  );
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

describe('AddStocks price', () => {
  it('explains what an empty price means for each kind of transaction', async () => {
    expect(container.textContent).toContain('Leave empty to use the closing price');

    await pick('Bonds');
    expect(container.textContent).toMatch(/Leave empty to use the face value(?! plus)/);

    await pick('Sell');
    expect(container.textContent).toContain('face value plus interest accrued');
  });

  it('shows the message when no price could be found', async () => {
    apiClient.post.mockRejectedValue({ response: { data: { price: ['Enter the price.'] } } });

    await act(async () =>
      container
        .querySelector('form')
        .dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    );

    expect(container.querySelector('[role="alert"]').textContent).toBe('Enter the price.');
  });
});
