# Chat-only scrolling and message motion

User requests stationary chat page/composer with only chat history scrolling, plus
smoother arrival of new replies. Implement within existing US4 branch; source
snapshots/panel, provider behavior, permissions and history persistence unchanged.

Use a viewport-bounded chat shell (100dvh with existing margins), flex main with
min-height:0, and one independently scrollable named/focusable conversation region.
Keep non-chat screens unchanged. Compact chrome on short viewports so log and Send
remain reachable. Keep About content inspectable, input editable, sources modal
functional and native no-JS reply/source inspection available.

Own submissions reveal the new pending turn immediately by scrolling the log only.
On completion follow the new response only if within 64px of the latest message
and the evidence panel is closed; preserve older-message reading position otherwise.
Use a 160ms question entrance and 220ms reply/source-control opacity/6px-rise
animation. Reduced motion disables animation and uses instant scrolling. No fake
streaming, timers simulating generation, new persistence or backend changes.

Browser regression: 9+ turns, stable composer position, document fit, independent
log overflow and keyboard reachability; deferred reply after scrolling to older
messages, normal/reduced motion, 320x560 mobile and 700x400 short viewport with
visible Send. Retain citation/source modal/no-JS and existing chat regressions.
Root overflow diagnostics also check hidden accessibility labels remain contained
inside the scroll region. Fresh review before commit.
