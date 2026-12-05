(() => {
  'use strict';
  const form = document.querySelector('#question-form');
  if (!form || !window.fetch || !window.DOMParser) return;
  const input = form.querySelector('textarea');
  const button = form.querySelector('button[type="submit"]');
  const transcript = document.querySelector('#transcript');
  const conversation = transcript.closest('.conversation');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const nearLatest = () => conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight <= 64;
  const showLatest = smooth => conversation.scrollTo({
    top: conversation.scrollHeight, behavior: smooth && !reducedMotion.matches ? 'smooth' : 'instant',
  });
  const status = document.querySelector('#request-status');
  const errors = document.querySelector('#question-errors');
  let pending = false;
  let draftRevision = 0;

  function pendingTurn(question) {
    const article = document.createElement('article');
    article.className = 'turn message-sending';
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

  const sourcesPanel = document.querySelector('#sources-panel');
  const panelContent = sourcesPanel?.querySelector('.evidence-content');
  const supportsPanel = sourcesPanel && typeof sourcesPanel.showModal === 'function';
  let activeSources = null;

  function prepareCitations(turn) {
    if (!supportsPanel) return;
    const sources = turn.querySelector('.turn-sources');
    if (!sources) return;
    sources.open = false;
    turn.querySelectorAll('.citation-link, .sources-toggle').forEach(control => {
      control.setAttribute('aria-haspopup', 'dialog');
      control.setAttribute('aria-controls', 'sources-panel');
    });
  }
  transcript.querySelectorAll('.turn').forEach(prepareCitations);

  if (supportsPanel) {
    sourcesPanel.querySelector('.close-sources').addEventListener('click', () => sourcesPanel.close());
    sourcesPanel.addEventListener('keydown', event => {
      if (event.key !== 'Tab') return;
      const controls = [...sourcesPanel.querySelectorAll('button, summary, a[href], [tabindex]')]
        .filter(control => !control.disabled && control.tabIndex >= 0 && control.getClientRects().length);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    });
    sourcesPanel.addEventListener('close', () => {
      if (!activeSources) return;
      const {content, home, opener} = activeSources;
      home.replaceWith(content);
      activeSources = null;
      document.documentElement.classList.remove('sources-panel-open');
      if (opener.isConnected) opener.focus({preventScroll: true});
    });
    sourcesPanel.addEventListener('click', event => {
      const bounds = sourcesPanel.getBoundingClientRect();
      if (event.target === sourcesPanel && (event.clientX < bounds.left || event.clientX > bounds.right ||
          event.clientY < bounds.top || event.clientY > bounds.bottom)) sourcesPanel.close();
    });
  }

  transcript.addEventListener('click', event => {
    const control = event.target.closest('a.citation-link, .sources-toggle');
    if (!control) return;
    const turn = control.closest('.turn');
    const summary = control.matches('a.citation-link') ? document.getElementById(control.hash.slice(1)) : null;
    if (summary && (!turn?.contains(summary) || !summary.matches('.source-card > summary'))) return;
    if (supportsPanel) {
      const content = turn?.querySelector('.sources-content');
      if (!content || activeSources) return;
      event.preventDefault();
      const home = document.createComment('source snapshot location');
      content.before(home);
      activeSources = {content, home, opener: control};
      panelContent.append(content);
      sourcesPanel.showModal();
      document.documentElement.classList.add('sources-panel-open');
      if (summary) {
        summary.parentElement.open = true;
        summary.focus({preventScroll: true});
        summary.scrollIntoView({block: 'nearest'});
      }
    } else if (summary) {
      event.preventDefault();
      summary.closest('.turn-sources').open = true;
      summary.parentElement.open = true;
      summary.focus({preventScroll: true});
      summary.scrollIntoView({block: 'nearest'});
    }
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
    showLatest(false);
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
      const followLatest = nearLatest() && !sourcesPanel?.open;
      const readingPosition = conversation.scrollTop;
      const renderedTurn = document.importNode(turn, true);
      renderedTurn.classList.add('reply-arriving');
      prepareCitations(renderedTurn);
      placeholder.replaceWith(renderedTurn);
      if (followLatest) showLatest(true);
      else conversation.scrollTo({top: readingPosition, behavior: 'instant'});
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
      const followLatest = nearLatest() && !sourcesPanel?.open;
      const readingPosition = conversation.scrollTop;
      const reply = placeholder.querySelector('.answer');
      reply.className = 'bubble answer error';
      reply.textContent = 'Your question could not be answered. Check your connection or sign-in, then try again.';
      placeholder.removeAttribute('data-pending-turn');
      placeholder.setAttribute('aria-label', 'Question and failed response');
      placeholder.classList.add('reply-arriving');
      if (followLatest) showLatest(true);
      else conversation.scrollTo({top: readingPosition, behavior: 'instant'});
      status.textContent = reply.textContent;
    } finally {
      pending = false;
      button.disabled = false;
      button.removeAttribute('aria-busy');
    }
  });
})();
