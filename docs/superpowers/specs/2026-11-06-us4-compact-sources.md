# US4 compact sources interaction

User requests ChatGPT-inspired citations that feel natural in the conversation,
without an evidence section/timestamps/filenames following every answer. Authorized
in chat to polish implementation. Keep existing vintage palette and type hierarchy.

Enhanced UI: small inline numbered chips plus one quiet Sources/count disclosure
beneath each reply. Either opens a native modal side panel, full-width on mobile.
Chips open/focus the relevant source; Sources opens the list. Keep exact quotes,
optional full passage context, generated timestamp and snapshot caveat in that panel.
Close button, Escape and backdrop restore focus to the trigger; lock background
scrolling while modal is open. Native dialog supplies modal focus containment.

Move each turn's existing immutable source-content node into the panel and restore
it on close; never clone source IDs, refetch source text, or reconstruct evidence.
Turn-specific anchors and source state remain independent. No extra provider call.
NoJS/unsupported-dialog fallback retains visible source summaries and native source
inspection. The initial server-rendered outer disclosure is open for that fallback;
enhancement closes it before display/insertion and routes interaction to the panel.

Preserve literal text, status/failure/partial/conflict behavior, optimistic chat,
keyboard/IME, form/CSRF/access/no-store and no persistent history. Verify first with
failing browser tests, then two-turn keyboard/focus/close/Escape/modal/mobile/no-JS
checks plus existing suite. Fresh review before committing locally.
