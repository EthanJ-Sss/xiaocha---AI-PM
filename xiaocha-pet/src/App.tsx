import { useState, useRef, useEffect, useCallback } from "react";
import { invoke } from "@tauri-apps/api/core";
import PetCharacter from "./components/PetCharacter";
import ChatBubble from "./components/ChatBubble";
import ChatPanel from "./components/ChatPanel";
import { createPetEngine, type PetState, type PetPosition } from "./engine/PetEngine";
import { streamChat, type ChatMessage } from "./api/gateway";
import "./App.css";

export default function App() {
  const [position, setPosition] = useState<PetPosition>({ x: 0, y: 0 });
  const [petState, setPetState] = useState<PetState>("idle");
  const [facingRight, setFacingRight] = useState(true);
  const [chatOpen, setChatOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [bubbleText, setBubbleText] = useState("");
  const [bubbleVisible, setBubbleVisible] = useState(false);

  const engineRef = useRef<ReturnType<typeof createPetEngine> | null>(null);
  const dragRef = useRef({ dragging: false, offsetX: 0, offsetY: 0 });
  const bubbleTimerRef = useRef<number>(0);

  useEffect(() => {
    const engine = createPetEngine({
      onPositionChange: setPosition,
      onStateChange: setPetState,
      onDirectionChange: setFacingRight,
    });
    engineRef.current = engine;
    engine.start();
    return () => engine.stop();
  }, []);

  const handleMouseEnter = useCallback(() => {
    invoke("set_cursor_passthrough", { ignore: false });
  }, []);

  const handleMouseLeave = useCallback(() => {
    if (!dragRef.current.dragging && !chatOpen) {
      invoke("set_cursor_passthrough", { ignore: true });
    }
  }, [chatOpen]);

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    dragRef.current = {
      dragging: true,
      offsetX: e.clientX - position.x,
      offsetY: e.clientY - position.y,
    };
    engineRef.current?.setState("dragging");
  }, [position]);

  useEffect(() => {
    function handleMouseMove(e: MouseEvent) {
      if (!dragRef.current.dragging) return;
      engineRef.current?.setPosition(
        e.clientX - dragRef.current.offsetX,
        e.clientY - dragRef.current.offsetY,
      );
    }

    function handleMouseUp() {
      if (!dragRef.current.dragging) return;
      dragRef.current.dragging = false;
      engineRef.current?.setState("idle");
      if (!chatOpen) {
        invoke("set_cursor_passthrough", { ignore: true });
      }
    }

    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
  }, [chatOpen]);

  const handleClick = useCallback(() => {
    if (dragRef.current.dragging) return;
    setChatOpen((prev) => {
      const next = !prev;
      if (!next) {
        invoke("set_cursor_passthrough", { ignore: true });
      }
      return next;
    });
  }, []);

  const handleSend = useCallback((text: string) => {
    const userMsg: ChatMessage = { role: "user", content: text };
    setMessages((prev) => [...prev, userMsg]);
    engineRef.current?.setState("thinking");

    setMessages((prev) => [...prev, { role: "assistant", content: "", streaming: true }]);

    streamChat(
      messages,
      text,
      (fullSoFar) => {
        engineRef.current?.setState("speaking");
        setMessages((prev) => {
          const updated = [...prev];
          updated[updated.length - 1] = { role: "assistant", content: fullSoFar, streaming: true };
          return updated;
        });
      },
      (fullText) => {
        setMessages((prev) => {
          const updated = [...prev];
          updated[updated.length - 1] = { role: "assistant", content: fullText, streaming: false };
          return updated;
        });
        engineRef.current?.setState("idle");
        setBubbleText(fullText);
        setBubbleVisible(true);
        clearTimeout(bubbleTimerRef.current);
        bubbleTimerRef.current = window.setTimeout(() => setBubbleVisible(false), 8000);
      },
      (err) => {
        setMessages((prev) => [
          ...prev.slice(0, -1),
          { role: "system", content: `Error: ${err}` },
        ]);
        engineRef.current?.setState("idle");
      },
    );
  }, [messages]);

  const handleCloseChat = useCallback(() => {
    setChatOpen(false);
    invoke("set_cursor_passthrough", { ignore: true });
  }, []);

  return (
    <div className="xiaocha-root">
      <div
        className="xiaocha-pet-container"
        style={{ transform: `translate(${position.x}px, ${position.y}px)` }}
      >
        <ChatBubble text={bubbleText} visible={bubbleVisible && !chatOpen} />

        <div
          className="xiaocha-interactive-zone"
          onMouseEnter={handleMouseEnter}
          onMouseLeave={handleMouseLeave}
          onMouseDown={handleMouseDown}
          onClick={handleClick}
        >
          <PetCharacter state={petState} facingRight={facingRight} />
        </div>

        {chatOpen && (
          <div className="xiaocha-panel-anchor" onMouseEnter={handleMouseEnter}>
            <ChatPanel
              messages={messages}
              visible={chatOpen}
              onSend={handleSend}
              onClose={handleCloseChat}
            />
          </div>
        )}
      </div>
    </div>
  );
}
