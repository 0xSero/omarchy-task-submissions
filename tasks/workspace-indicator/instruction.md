After replacing the active workspace number with a hollow square on my Omarchy bar, one slot disappears. When focus changes, the remaining numbers slide over and clicks can select the wrong workspace.

Repair the standalone Qt Quick reproduction in `/app`. Keep five adjacent 24-pixel buttons in order, numbered 1–5. The focused slot should show only the existing hollow square; the others should show their normal numbers. Clicking anywhere inside a slot should request that workspace exactly once, including when it is already focused. Focus belongs to the compositor: a request alone must not move the marker, and an external focus change must move it without sending another request.

Keep the bar's `activeWorkspace` input and `switchRequested(int)` signal, its current appearance, and the shared button's behavior of hiding empty entries for other bar users.
