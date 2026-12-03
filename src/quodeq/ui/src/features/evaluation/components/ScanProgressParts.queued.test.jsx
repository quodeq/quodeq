import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { ScanProgressBody } from './ScanProgressParts.jsx';

const wait = {
  server: 'http://localhost:11434', ahead: 2, aside: false, since: 's',
  holder: { label: 'run r0', pid: 11, exclusive: true, since: 's0' },
};

function renderBody(job) {
  return render(
    <ScanProgressBody
      job={job} status={job.status} isRunning isFailed={false} isLost={false} progress={null}
      detailOpen={false} toggleDetail={vi.fn()} consoleOpen={false} toggleConsole={vi.fn()} jobId={job.jobId}
    />,
  );
}

describe('ScanProgressBody for a queued run', () => {
  it('says why the run is not moving and stills the bar', () => {
    const { container } = renderBody({ jobId: 'j', status: 'running', logs: [], queueWait: wait });
    expect(screen.getByRole('status')).toHaveTextContent(
      'Waiting for the model server at localhost:11434. In use by run r0, an exclusive run. 2 runs go first.',
    );
    expect(container.querySelector('.scan-progress__bar-fill--live')).toBeNull();
  });

  it('shows no notice and a live bar once the run holds the server', () => {
    const { container } = renderBody({ jobId: 'j', status: 'running', logs: [] });
    expect(screen.queryByRole('status')).toBeNull();
    expect(container.querySelector('.scan-progress__bar-fill--live')).not.toBeNull();
  });
});
