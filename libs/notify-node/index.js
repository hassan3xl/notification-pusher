class NotifyClient {
  /**
   * Node.js SDK client for the Internal Notification Server.
   * Uses Node's built-in global fetch (requires Node.js v18+).
   *
   * @param {string} baseUrl - Base URL of the notification server (e.g. 'http://notification-service:8000')
   * @param {string} apiKey - API Key for ingestion authentication
   * @param {{ timeoutMs?: number, maxRetries?: number }} [options]
   */
  constructor(baseUrl, apiKey, options = {}) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.apiKey = apiKey;
    this.timeoutMs = options.timeoutMs ?? 5000;
    this.maxRetries = options.maxRetries ?? 2;
  }

  async _postWithRetry(path, body) {
    const url = `${this.baseUrl}${path}`;
    let lastError;

    for (let attempt = 0; attempt <= this.maxRetries; attempt++) {
      try {
        const response = await fetch(url, {
          method: "POST",
          headers: {
            "X-API-Key": this.apiKey,
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(this.timeoutMs),
        });

        if (response.status >= 500 && attempt < this.maxRetries) {
          await new Promise((r) => setTimeout(r, 250 * 2 ** attempt));
          continue;
        }

        if (!response.ok) {
          const errorText = await response.text();
          throw new Error(
            `Notification request failed with status ${response.status}: ${errorText}`
          );
        }

        return response.json();
      } catch (err) {
        lastError = err;
        const isClientHttpError =
          err instanceof Error && err.message.startsWith("Notification request failed with status 4");
        if (attempt < this.maxRetries && !isClientHttpError) {
          await new Promise((r) => setTimeout(r, 250 * 2 ** attempt));
          continue;
        }
        throw err;
      }
    }

    throw lastError;
  }

  /**
   * Send a notification to a specific channel.
   *
   * @param {string} channel - Target channel name or user ID
   * @param {string} title - Notification title
   * @param {string} body - Notification body content
   * @param {Record<string, any> | null} [payload] - Optional custom JSON object payload
   * @param {{ recipientId?: string, category?: 'info'|'success'|'warning'|'error' }} [options]
   * @returns {Promise<any>}
   */
  async sendNotification(channel, title, body, payload = null, options = {}) {
    const requestBody = {
      channel,
      title,
      body,
      category: options.category || "info",
      payload: payload || {},
    };
    if (options.recipientId) {
      requestBody.recipient_id = options.recipientId;
    }
    return this._postWithRetry("/api/v1/notifications/notify", requestBody);
  }

  /**
   * Mint a short-lived JWT so a frontend user can subscribe to `channel`
   * via Socket.IO and read/acknowledge their notifications.
   *
   * @param {string} channel
   * @param {number} [expiresSeconds=3600]
   * @returns {Promise<{ token: string, channel: string, expires_seconds: number }>}
   */
  async createChannelToken(channel, expiresSeconds = 3600) {
    return this._postWithRetry("/api/v1/auth/channel-token", {
      channel,
      expires_seconds: expiresSeconds,
    });
  }
}

module.exports = { NotifyClient };
