# US2 home and visual refinement

Approved in chat: use the final simplified vintage-window home/chat mockup.
Warm cream canvas surfaces, orange title bar, amber actions, pale green replies,
one readable sans-serif family, consistent thin brown borders and small shadows.
No oversized signage, ornamental graphics, extra dashboards or profile controls.

Home at `/` supplies staff sign-in, a fixed demo chat entry, and an upload link.
Existing uploader moves to GET `/documents/`; POST `/upload/` remains unchanged,
redirecting to its preview on `/documents/`. Existing upload extraction stays intact.
A configurable DEMO_CARE_PROFILE_ID selects only a `[DEMO]` profile. Without it,
the first `[DEMO]` profile is the testing default. Missing/malformed configuration
shows an unavailable state rather than a broken link or selecting a private profile.
Only active staff see the demo identity. This is a testing entry point, not care
profile authorization, switching, account management, or a new document manager.

Shared window/header/nav/footer style home, chat, upload and chat-access screens.
Chat preserves form IDs, escaping, result states, page-local transcript, Enter/
Shift+Enter behavior, CSRF and staff guard. Responsive layout and visible focus.

Validation: failing home navigation/configuration/access tests first, then existing
chat/upload regressions and actual Chrome enhanced/fallback/navigation/mobile tests.
Fresh review of this change before final commit. No RAG generation changes or new
live-provider quality claims.
