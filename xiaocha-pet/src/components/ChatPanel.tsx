import { useState, useRef, useEffect } from "react";
import type { ChatMessage } from "../api/gateway";

interface Props {
  messages: ChatMessage[];
  visible: boolean;
  onSend: (text: string) => void;
  onClose: () => void;
}

export default function ChatPanel({ messages, visible, onSend, onClose }: Props) {
  const [text, setText] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    if (visible) inputRef.current?.focus();
  }, [visible]);

  if (!visible) return null;

  function handleSubmit(e?: React.FormEvent) {
    e?.preventDefault();
    const trimmed = text.trim();
    if (!trimmed) return;
    onSend(trimmed);
    setText("");
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  }

  return (
    <div className="xiaocha-panel">
      <div className="xiaocha-panel-header">
        <span>Chat with Xiaocha</span>
        <button className="xiaocha-panel-close" onClick={onClose}>x</button>
      </div>
      <div className="xiaocha-panel-messages">
        {messages.length === 0 && (
          <div className="xiaocha-panel-empty">Click to start chatting!</div>
        )}
        {messages.map((msg, i) => (
          <div key={i} className={`xiaocha-msg xiaocha-msg-${msg.role}${msg.streaming ? " streaming" : ""}`}>
            {msg.content}
          </div>
        ))}
        <div ref={endRef} />
      </div>
      <form className="xiaocha-panel-input" onSubmit={handleSubmit}>
        <input
          ref={inputRef}
          type="text"
          placeholder="Say something..."
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button type="submit" disabled={!text.trim()}>Send</button>
      </form>
    </div>
  );
}
