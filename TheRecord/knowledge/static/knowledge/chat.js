(() => {
  'use strict';
  const form = document.querySelector('#question-form');
  if (!form || !window.fetch || !window.DOMParser) return;
  const input = form.querySelector('textarea');
  const button = form.querySelector('button[type="submit"]');
  const transcript = document.querySelector('#transcript');
  const status = document.querySelector('#request-status');
  const errors = document.querySelector('#question-errors');
  let pending = false;

  document.querySelector('#keyboard-help').hidden = false;
  input.addEventListener('keydown', event => {
    // Enter confirms an IME composition rather than submitting the question.
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      if (!pending && !event.repeat) form.requestSubmit();
    }
  });

  input.addEventListener('input', () => {
    input.removeAttribute('aria-invalid');
    errors.replaceChildren();
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (pending) return;
    if (!form.reportValidity()) return;
    const submitted = input.value;
    const payload = new FormData(form);
    pending = true;
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    errors.replaceChildren();
    input.removeAttribute('aria-invalid');
    status.textContent = 'Looking in the saved information…';
    try {
      const response = await fetch(form.action, {
        method: 'POST', body: payload, credentials: 'same-origin', mode: 'same-origin',
        headers: {'X-Record-Fragment': 'turn'}, redirect: 'error', cache: 'no-store',
      });
      if (response.headers.get('X-Record-Fragment') !== 'turn' ||
          !/^text\/html(?:;|$)/i.test(response.headers.get('Content-Type') || '')) {
        throw new Error('Unexpected response');
      }
      const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
      const turn = parsed.body.firstElementChild;
      if (parsed.body.children.length !== 1 || !turn?.matches('article.turn[data-turn-id][data-success]') ||
          !['true', 'false'].includes(turn.dataset.success)) {
        throw new Error('Unexpected fragment');
      }
      transcript.append(document.importNode(turn, true));
      document.querySelector('#welcome').hidden = true;
      if (response.ok && turn.dataset.success === 'true') {
        if (input.value === submitted) input.value = '';
        status.textContent = 'Response added to the conversation.';
      } else {
        if (response.status === 400) {
          const correction = turn.querySelector('.answer p')?.textContent || 'Check your question and try again.';
          if (input.value === submitted) {
            input.setAttribute('aria-invalid', 'true');
            errors.textContent = correction;
          }
          status.textContent = `The submitted question needs a correction: ${correction}`;
        } else {
          status.textContent = 'Your question could not be answered. Read the response above; you can edit your question and try again.';
        }
      }
    } catch {
      status.textContent = 'Your question could not be answered. Check your connection or staff sign-in, then try again.';
    } finally {
      pending = false;
      button.disabled = false;
      button.removeAttribute('aria-busy');
    }
  });
})();
