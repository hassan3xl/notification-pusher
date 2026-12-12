export interface NotifyClientOptions {
  timeoutMs?: number;
  maxRetries?: number;
}

export interface SendNotificationOptions {
  recipientId?: string;
  category?: "info" | "success" | "warning" | "error";
}

export interface NotificationResponse {
  id: string;
  channel: string;
  recipient_id?: string | null;
  source_app?: string | null;
  category: string;
  title: string;
  body: string;
  payload?: Record<string, any> | null;
  status: string;
  created_at: string;
  read_at?: string | null;
}

export interface ChannelTokenResponse {
  token: string;
  channel: string;
  expires_seconds: number;
}

export class NotifyClient {
  constructor(baseUrl: string, apiKey: string, options?: NotifyClientOptions);
  sendNotification(
    channel: string,
    title: string,
    body: string,
    payload?: Record<string, any> | null,
    options?: SendNotificationOptions
  ): Promise<NotificationResponse>;
  createChannelToken(
    channel: string,
    expiresSeconds?: number
  ): Promise<ChannelTokenResponse>;
}
