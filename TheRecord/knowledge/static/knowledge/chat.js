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
  let draftRevision = 0;

  function pendingTurn(question) {
    const article = document.createElement('article');
    article.className = 'turn';
    article.dataset.pendingTurn = '';
    article.setAttribute('aria-label', 'Question awaiting a response');
    const sent = document.createElement('div');
    sent.className = 'bubble question';
    const text = document.createElement('p');
    text.textContent = question;
    sent.append(text);
    const reply = document.createElement('div');
    reply.className = 'bubble answer loading';
    const dots = document.createElement('span');
    dots.className = 'loading-dots';
    dots.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 3; i++) dots.append(document.createElement('span'));
    const label = document.createElement('span');
    label.textContent = 'Looking through your records…';
    reply.append(dots, label);
    article.append(sent, reply);
    return article;
  }

  transcript.addEventListener('click', event => {
    const marker = event.target.closest('a.citation-link');
    if (!marker) return;
    const turn = marker.closest('.turn');
    const summary = document.getElementById(marker.hash.slice(1));
    if (!summary || !turn?.contains(summary) || !summary.matches('.source-card > summary')) return;
    event.preventDefault();
    summary.parentElement.open = true;
    summary.focus({preventScroll: true});
    summary.scrollIntoView({block: 'nearest'});
  });

  input.addEventListener('keydown', event => {
    // Enter confirms an IME composition rather than submitting the question.
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      if (!pending && !event.repeat) form.requestSubmit();
    }
  });

  input.addEventListener('input', () => {
    draftRevision++;
    input.removeAttribute('aria-invalid');
    errors.replaceChildren();
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (pending) return;
    if (!form.reportValidity()) return;
    const submitted = input.value;
    const payload = new FormData(form);
    const submittedRevision = draftRevision;
    const placeholder = pendingTurn(submitted.trim());
    const restoreUntouchedDraft = () => {
      if (draftRevision === submittedRevision && input.value === '') input.value = submitted;
    };
    pending = true;
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    errors.replaceChildren();
    input.removeAttribute('aria-invalid');
    input.value = '';
    transcript.append(placeholder);
    document.querySelector('#welcome').hidden = true;
    placeholder.scrollIntoView({block: 'nearest'});
    status.textContent = 'Question sent. Looking in the saved information…';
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
      placeholder.replaceWith(document.importNode(turn, true));
      document.querySelector('#welcome').hidden = true;
      if (response.ok && turn.dataset.success === 'true') {
        status.textContent = 'Response added to the conversation.';
      } else {
        restoreUntouchedDraft();
        if (response.status === 400) {
          const correction = turn.querySelector('.answer p')?.textContent || 'Check your question and try again.';
          if (input.value === submitted && draftRevision === submittedRevision) {
            input.setAttribute('aria-invalid', 'true');
            errors.textContent = correction;
          }
          status.textContent = `The submitted question needs a correction: ${correction}`;
        } else {
          status.textContent = 'Your question could not be answered. Read the response above; you can edit your question and try again.';
        }
      }
    } catch {
      restoreUntouchedDraft();
      const reply = placeholder.querySelector('.answer');
      reply.className = 'bubble answer error';
      reply.textContent = 'Your question could not be answered. Check your connection or staff sign-in, then try again.';
      placeholder.removeAttribute('data-pending-turn');
      placeholder.setAttribute('aria-label', 'Question and failed response');
      status.textContent = reply.textContent;
    } finally {
      pending = false;
      button.disabled = false;
      button.removeAttribute('aria-busy');
    }
  });
})();
