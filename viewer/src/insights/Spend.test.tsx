import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { insightsSessionSchema, type InsightsSession } from '@/core/insights';
import { KpiTiles, SpendPanel } from './panels';

function session(agentTool: string, costUsd: number | null = null, prsCreated = 0) {
  return insightsSessionSchema.parse({
    sessionId: agentTool,
    agentTool,
    sessionDate: '2026-12-01',
    facts: {
      prsCreated,
      hasCost: costUsd !== null,
      costUsd: costUsd ?? 0,
      costByModel: costUsd === null ? {} : { sample: costUsd },
    },
  });
}

function text(rows: InsightsSession[]) {
  const div = document.createElement('div');
  div.innerHTML = renderToStaticMarkup(<><KpiTiles rows={rows} /><SpendPanel rows={rows} /></>);
  return div.textContent;
}

describe('Insights spend coverage', () => {
  it('distinguishes unpriced sessions from a measured zero', () => {
    const body = text([session('claude-code'), session('codex')]);
    expect(body).toContain('2 sessions without cost data');
    expect(body).not.toContain('Cursor');
    expect(body).not.toContain('$0.00');
    expect(body).toContain('No sessions with cost data in this window.');
    expect(body).toContain('No PRs from priced sessions');
  });

  it('shows a reported zero even if another session has no data', () => {
    const measured = session('claude-code', 0, 1);
    const body = text([measured, session('codex', null, 2)]);
    expect(body).toContain('$0.00');
    expect(body).toContain('1 session without cost data');
    expect(body).toContain('spend ÷ 1 PR from priced sessions');
  });

  it('counts excluded sessions without guessing the source', () => {
    const body = text([session('kiro'), session('codex', 2)]);
    expect(body).toContain('$2.00');
    expect(body).toContain('1 session without cost data');
    expect(body).not.toContain('Cursor');
  });

  it('uses only PRs from priced sessions in the displayed denominator', () => {
    const body = text([session('cursor', null, 1), session('claude-code', 4, 2)]);
    expect(body).toContain('$2.00');
    expect(body).toContain('spend ÷ 2 PRs from priced sessions');
    expect(body).not.toContain('spend ÷ 3');
  });

  it('keeps the price explanation for fully priced samples', () => {
    expect(text([session('claude-code', 3)])).toContain('at list API prices');
  });
});
