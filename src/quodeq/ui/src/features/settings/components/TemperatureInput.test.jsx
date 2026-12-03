import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { TemperatureInput } from './TemperatureInput.jsx';

const ERROR_CLASS = 'settings-model-input--required';

function renderField(props = {}) {
  const onCommit = vi.fn();
  const { container } = render(<TemperatureInput value="0.7" onCommit={onCommit} {...props} />);
  return { onCommit, input: within(container).getByLabelText('Temperature'), container };
}

function leaveWith(input, typed) {
  fireEvent.change(input, { target: { value: typed } });
  fireEvent.blur(input);
}

describe('TemperatureInput error state', () => {
  it('an invalid value takes the model field\'s error border and is tied to its message', () => {
    const { onCommit, input, container } = renderField();
    leaveWith(input, '5');
    const message = within(container).getByRole('alert');
    expect(onCommit).not.toHaveBeenCalled();
    expect(input).toHaveClass('settings-model-input', ERROR_CLASS);
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveAttribute('aria-describedby', message.id);
    expect(message.id).not.toBe('');
    expect(message).toHaveTextContent('Not saved. Type a number from 0 to 2 with at most two decimals, such as 0.7. Still using 0.7.');
  });

  it('a valid value shows the field as it always was', () => {
    const { onCommit, input, container } = renderField();
    leaveWith(input, '0.5');
    expect(onCommit).toHaveBeenCalledWith('0.5');
    expect(input.className).toBe('settings-model-input');
    expect(input).not.toHaveAttribute('aria-invalid');
    expect(input).not.toHaveAttribute('aria-describedby');
    expect(within(container).queryByRole('alert')).toBeNull();
  });

  it('fixing the value clears the error border and the description', () => {
    const { input } = renderField();
    leaveWith(input, 'warm');
    expect(input).toHaveClass(ERROR_CLASS);
    leaveWith(input, '0.7');
    expect(input).not.toHaveClass(ERROR_CLASS);
    expect(input).not.toHaveAttribute('aria-invalid');
    expect(input).not.toHaveAttribute('aria-describedby');
  });

  it('keeps a caller\'s own class and adds the error class to it', () => {
    const { input } = renderField({ className: 'settings-model-input reviewer-temp' });
    leaveWith(input, '9');
    expect(input).toHaveClass('settings-model-input', 'reviewer-temp', ERROR_CLASS);
  });

  it('two fields on one screen point at their own messages', () => {
    render(<><TemperatureInput value="" onCommit={vi.fn()} /><TemperatureInput value="" onCommit={vi.fn()} /></>);
    const [first, second] = screen.getAllByLabelText('Temperature');
    leaveWith(first, '9');
    leaveWith(second, '9');
    expect(first.getAttribute('aria-describedby')).not.toBe(second.getAttribute('aria-describedby'));
  });
});
