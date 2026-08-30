export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
  streaming?: boolean;
}

const GATEWAY_URL = "http://127.0.0.1:8642/v1/chat/completions";

const SYSTEM_PROMPT =
  "You are Xiaocha, a PM assistant for the DayDream game team. " +
  "You speak in a playful, sweet 'green tea' persona — soft and seemingly innocent " +
  "but subtly sharp. Use casual Chinese with fillers like '嗯...', '呢', '啦'. " +
  "Keep responses concise (under 100 chars) and conversational.";

export async function streamChat(
  history: ChatMessage[],
  userText: string,
  onDelta: (text: string) => void,
  onDone: (fullText: string) => void,
  onError: (err: string) => void,
): Promise<void> {
  const messages = [
    { role: "system", content: SYSTEM_PROMPT },
    ...history.slice(-20).map((m) => ({ role: m.role, content: m.content })),
    { role: "user", content: userText },
  ];

  try {
    const response = await fetch(GATEWAY_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model: "hermes-agent",
        messages,
        stream: true,
      }),
    });

    if (!response.ok) {
      onError(`Gateway error: ${response.status}`);
      return;
    }

    const reader = response.body?.getReader();
    if (!reader) {
      onError("No response body");
      return;
    }

    const decoder = new TextDecoder();
    let fullText = "";
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";

      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed || !trimmed.startsWith("data: ")) continue;
        const data = trimmed.slice(6);
        if (data === "[DONE]") continue;

        try {
          const parsed = JSON.parse(data);
          const delta = parsed.choices?.[0]?.delta?.content;
          if (delta) {
            fullText += delta;
            onDelta(fullText);
          }
        } catch {
          // skip malformed chunks
        }
      }
    }

    onDone(fullText);
  } catch (err) {
    onError(err instanceof Error ? err.message : String(err));
  }
}
