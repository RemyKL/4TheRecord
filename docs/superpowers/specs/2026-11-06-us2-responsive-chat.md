# US2 chat feedback and visual refinement

User request: declutter explanatory copy, strengthen vintage typography and visual
identity without bloating the layout, and immediately display submitted messages
with a loading reply. History persistence remains explicitly out of scope.

Implementation: consistent archival display type for headings/brand, readable
humanist system sans for conversation/control text, original code-native record-card
illustration and small archive stamp. Keep established orange/cream/amber/green
palette and shared window layout. Put limits, single-turn policy and history note
inside an accessible native About disclosure. Keep errors explicit, synthetic-data
notice visible, field label available to assistive technology, and keyboard helper.

On enhanced submit: capture question/payload, clear composer, append literal-text
question and animated pending reply immediately. Replace the pending turn with the
same escaped server partial when complete; never duplicate the turn. On transport
failure retain question and replace loader with explicit failure. Restore the failed
input only if no draft edit has occurred since sending. Operational and validation
failures remain distinct, one request at a time, no retries or simulated streaming.
Progress/completion uses a preexisting short live region outside busy content.
Reduced motion disables animation. No database/provider/auth changes.

Verification: browser regression RED before behavior implementation; delayed fetch
checks immediate question, escaping, loader, composer clearing and immutable new
drafts; check errors, network failure, explicitly cleared drafts, reduced motion,
keyboard, no-JS, mobile and navigation, plus existing Django suite. Fresh review of
whole change before final commit. Visual checks of rendered home/chat/pending state.
