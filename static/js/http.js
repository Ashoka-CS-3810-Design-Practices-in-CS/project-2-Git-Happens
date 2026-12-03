// Turns any server answer into {ok, status, data} with a message people can
// read (U2). Loaded on every page by base.html.
(function () {
  const MESSAGES = {
    400: "Something in what you sent needs fixing.",
    403: "You can't do that. If this page was open a long time, reload it and try again.",
    404: "That isn't there any more. It may have been closed or hidden.",
    409: "That has already changed. Reload the page to see where it stands now.",
    500: "Something went wrong on our side. Please try again in a minute."
  };
  function messageFor(status) {
    return MESSAGES[status] || MESSAGES[status >= 500 ? 500 : 400];
  }
  function read(response) {
    if (response.redirected && response.url.includes("/accounts/login")) {
      return Promise.resolve({ ok: false, status: 401, data: {
        error: "You've been logged out. Log in again, then come back to this page." } });
    }
    const isJSON = (response.headers.get("Content-Type") || "").includes("application/json");
    const body = isJSON ? response.json().catch(() => ({})) : Promise.resolve({});
    return body.then(data => {
      if (!response.ok && !data.error) data.error = messageFor(response.status);
      return { ok: response.ok, status: response.status, data };
    });
  }
  window.LFHttp = { read, messageFor,
    offline: "We couldn't reach the server. Check your connection and try again." };
})();
