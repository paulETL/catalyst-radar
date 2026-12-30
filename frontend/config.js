// API base URL. Local dev: FastAPI on :8000. Production: set to the public
// API origin (e.g. https://api.catalystradar.com.ng) before deploying to
// Cloudflare Pages. Empty string = same origin.
window.CATALYST_API_BASE =
  location.hostname === "localhost" || location.hostname === "127.0.0.1"
    ? "http://127.0.0.1:8000"
    : "";

// Public contact email shown in the footer. Leave empty until a real
// Catalyst Radar mailbox exists; the footer contact form works either way
// and stores messages via POST /api/contact. Set e.g. "hello@yourdomain".
window.CATALYST_CONTACT_EMAIL = "";
