/**
 * Xiaocha Avatar Dashboard Plugin
 *
 * Simple 2D desktop-pet style character with CSS animations.
 * No external dependencies — pure inline SVG + CSS class toggling.
 */
(function () {
  "use strict";

  var SDK = window.__HERMES_PLUGIN_SDK__;
  var React = SDK.React;
  var useState = SDK.hooks.useState;
  var useEffect = SDK.hooks.useEffect;
  var useCallback = SDK.hooks.useCallback;
  var useRef = SDK.hooks.useRef;

  var WS_RECONNECT_DELAY = 3000;
  var SESSION_ID = "avatar-" + Date.now().toString(36);

  // -------------------------------------------------------------------
  // SVG Character Component
  // -------------------------------------------------------------------

  function XiaochaCharacter(props) {
    var status = props.status || "idle";
    var cls = "xiaocha-character xiaocha-" + status;

    return React.createElement("div", { className: cls },
      React.createElement("svg", {
        viewBox: "0 0 200 280",
        xmlns: "http://www.w3.org/2000/svg",
        className: "xiaocha-svg",
      },
        // Hair back layer
        React.createElement("ellipse", {
          cx: "100", cy: "95", rx: "72", ry: "78",
          fill: "#2d5016", className: "xiaocha-hair-back",
        }),

        // Twin tails
        React.createElement("path", {
          d: "M32 85 Q15 130 25 180 Q30 195 38 185 Q45 150 42 110 Z",
          fill: "#3a6b1e", className: "xiaocha-tail-left",
        }),
        React.createElement("path", {
          d: "M168 85 Q185 130 175 180 Q170 195 162 185 Q155 150 158 110 Z",
          fill: "#3a6b1e", className: "xiaocha-tail-right",
        }),

        // Neck
        React.createElement("rect", {
          x: "88", y: "148", width: "24", height: "18", rx: "6",
          fill: "#fce4d6",
        }),

        // Body / shoulders
        React.createElement("path", {
          d: "M50 165 Q55 155 88 160 L112 160 Q145 155 150 165 L155 210 Q150 220 100 225 Q50 220 45 210 Z",
          fill: "#7ecb5a", className: "xiaocha-body",
        }),
        // Collar detail
        React.createElement("path", {
          d: "M88 160 L100 178 L112 160",
          fill: "none", stroke: "#fff", strokeWidth: "2", opacity: "0.7",
        }),

        // Face
        React.createElement("ellipse", {
          cx: "100", cy: "100", rx: "55", ry: "58",
          fill: "#fce4d6", className: "xiaocha-face",
        }),

        // Hair front bangs
        React.createElement("path", {
          d: "M45 80 Q50 45 75 35 Q90 28 100 30 Q110 28 125 35 Q150 45 155 80 Q145 65 130 60 Q115 55 100 58 Q85 55 70 60 Q55 65 45 80 Z",
          fill: "#3a6b1e", className: "xiaocha-bangs",
        }),
        // Side hair strands
        React.createElement("path", {
          d: "M48 82 Q42 100 44 125 Q46 130 50 120 Q52 100 50 85 Z",
          fill: "#3a6b1e",
        }),
        React.createElement("path", {
          d: "M152 82 Q158 100 156 125 Q154 130 150 120 Q148 100 150 85 Z",
          fill: "#3a6b1e",
        }),

        // Eyes
        React.createElement("g", { className: "xiaocha-eyes" },
          // Left eye
          React.createElement("ellipse", {
            cx: "78", cy: "102", rx: "10", ry: "12",
            fill: "#2d5016", className: "xiaocha-eye-left",
          }),
          React.createElement("ellipse", {
            cx: "80", cy: "99", rx: "4", ry: "5",
            fill: "#fff", opacity: "0.8",
          }),
          // Right eye
          React.createElement("ellipse", {
            cx: "122", cy: "102", rx: "10", ry: "12",
            fill: "#2d5016", className: "xiaocha-eye-right",
          }),
          React.createElement("ellipse", {
            cx: "124", cy: "99", rx: "4", ry: "5",
            fill: "#fff", opacity: "0.8",
          }),
          // Blink overlay (hidden by default, shown during blink)
          React.createElement("rect", {
            x: "66", y: "98", width: "24", height: "4", rx: "2",
            fill: "#fce4d6", className: "xiaocha-blink-left",
          }),
          React.createElement("rect", {
            x: "110", y: "98", width: "24", height: "4", rx: "2",
            fill: "#fce4d6", className: "xiaocha-blink-right",
          })
        ),

        // Blush
        React.createElement("ellipse", {
          cx: "65", cy: "115", rx: "10", ry: "5",
          fill: "#f5a0a0", opacity: "0.4",
        }),
        React.createElement("ellipse", {
          cx: "135", cy: "115", rx: "10", ry: "5",
          fill: "#f5a0a0", opacity: "0.4",
        }),

        // Mouth
        React.createElement("g", { className: "xiaocha-mouth" },
          // Smile (idle)
          React.createElement("path", {
            d: "M90 122 Q100 130 110 122",
            fill: "none", stroke: "#c77", strokeWidth: "2",
            strokeLinecap: "round",
            className: "xiaocha-mouth-smile",
          }),
          // Open mouth (speaking)
          React.createElement("ellipse", {
            cx: "100", cy: "124", rx: "7", ry: "5",
            fill: "#c77", className: "xiaocha-mouth-open",
          })
        ),

        // Thinking indicators (hidden by default)
        React.createElement("g", { className: "xiaocha-think-indicators" },
          React.createElement("text", {
            x: "155", y: "55", fontSize: "22",
            fill: "#7ecb5a", className: "xiaocha-think-q",
          }, "?"),
          React.createElement("circle", {
            cx: "148", cy: "65", r: "3", fill: "#7ecb5a", opacity: "0.5",
            className: "xiaocha-think-dot1",
          }),
          React.createElement("circle", {
            cx: "145", cy: "72", r: "2", fill: "#7ecb5a", opacity: "0.3",
            className: "xiaocha-think-dot2",
          })
        ),

        // Hair accessory (leaf/flower)
        React.createElement("circle", {
          cx: "68", cy: "62", r: "6",
          fill: "#a8e06a", stroke: "#7ecb5a", strokeWidth: "1.5",
        }),
        React.createElement("circle", {
          cx: "68", cy: "62", r: "2",
          fill: "#fff", opacity: "0.6",
        })
      )
    );
  }

  // -------------------------------------------------------------------
  // Avatar Panel (replaces old AvatarCanvas)
  // -------------------------------------------------------------------

  function AvatarPanel(props) {
    var status = props.status;

    var statusLabel = status === "thinking" ? "Thinking..."
      : status === "speaking" ? "Speaking..."
      : "Online";

    return React.createElement("div", { className: "xiaocha-avatar-panel" },
      React.createElement("div", {
        className: "xiaocha-status-badge " + status,
      },
        React.createElement("span", { className: "xiaocha-status-dot" }),
        statusLabel
      ),
      React.createElement(XiaochaCharacter, { status: status }),
      React.createElement("div", { className: "xiaocha-name-label" }, "Xiaocha")
    );
  }

  // -------------------------------------------------------------------
  // Chat Panel Component (unchanged from original)
  // -------------------------------------------------------------------

  function ChatPanel(props) {
    var messages = props.messages;
    var onSend = props.onSend;
    var connected = props.connected;
    var status = props.status;
    var muted = props.muted;
    var onToggleMute = props.onToggleMute;

    var inputRef = useRef(null);
    var messagesEndRef = useRef(null);
    var inputValue = useState("");
    var text = inputValue[0];
    var setText = inputValue[1];

    useEffect(function () {
      if (messagesEndRef.current) {
        messagesEndRef.current.scrollIntoView({ behavior: "smooth" });
      }
    }, [messages]);

    function handleSubmit(e) {
      if (e) e.preventDefault();
      var trimmed = text.trim();
      if (!trimmed || !connected || status !== "idle") return;
      onSend(trimmed);
      setText("");
      if (inputRef.current) inputRef.current.focus();
    }

    function handleKeyDown(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        handleSubmit();
      }
    }

    var messageElements = messages.map(function (msg, i) {
      var cls = "xiaocha-message " + msg.role;
      if (msg.streaming) cls += " streaming";
      return React.createElement("div", { key: i, className: cls }, msg.content);
    });

    var chatContent;
    if (messages.length === 0) {
      chatContent = React.createElement("div", { className: "xiaocha-welcome" },
        React.createElement("h3", null, "Hi, I'm Xiaocha"),
        React.createElement("p", null,
          "DayDream team's PM assistant. Type a message to start chatting!"
        )
      );
    } else {
      chatContent = React.createElement("div", { className: "xiaocha-messages" },
        messageElements,
        React.createElement("div", { ref: messagesEndRef })
      );
    }

    return React.createElement("div", { className: "xiaocha-chat-panel" },
      React.createElement("div", { className: "xiaocha-chat-header" },
        React.createElement("div", {
          className: "xiaocha-connection-dot " + (connected ? "connected" : "disconnected"),
        }),
        React.createElement("h2", null, "Chat with Xiaocha")
      ),
      chatContent,
      React.createElement("div", { className: "xiaocha-input-area" },
        React.createElement("input", {
          ref: inputRef,
          type: "text",
          placeholder: connected ? "Type a message..." : "Connecting...",
          value: text,
          onChange: function (e) { setText(e.target.value); },
          onKeyDown: handleKeyDown,
          disabled: !connected,
          autoFocus: true,
        }),
        React.createElement("button", {
          className: "xiaocha-volume-btn" + (muted ? " muted" : ""),
          onClick: onToggleMute,
          title: muted ? "Unmute" : "Mute",
        }, muted ? "\u{1F507}" : "\u{1F50A}"),
        React.createElement("button", {
          className: "xiaocha-send-btn",
          onClick: handleSubmit,
          disabled: !connected || !text.trim() || status !== "idle",
        }, "Send")
      )
    );
  }

  // -------------------------------------------------------------------
  // Audio Player utility (unchanged)
  // -------------------------------------------------------------------

  function createAudioPlayer() {
    var audioQueue = [];
    var playing = false;
    var _muted = false;

    function playNext() {
      if (audioQueue.length === 0 || _muted) {
        playing = false;
        return;
      }
      playing = true;
      var b64 = audioQueue.shift();
      var binary = atob(b64);
      var bytes = new Uint8Array(binary.length);
      for (var i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
      }
      var blob = new Blob([bytes], { type: "audio/mpeg" });
      var url = URL.createObjectURL(blob);
      var audio = new Audio(url);
      audio.onended = function () {
        URL.revokeObjectURL(url);
        playNext();
      };
      audio.onerror = function () {
        URL.revokeObjectURL(url);
        playNext();
      };
      audio.play().catch(function () { playNext(); });
    }

    return {
      enqueue: function (b64data) {
        audioQueue.push(b64data);
        if (!playing) playNext();
      },
      setMuted: function (m) {
        _muted = m;
        if (m) {
          audioQueue.length = 0;
          playing = false;
        }
      },
      clear: function () {
        audioQueue.length = 0;
        playing = false;
      },
    };
  }

  // -------------------------------------------------------------------
  // Main Avatar Page (simplified — no Live2D loading state)
  // -------------------------------------------------------------------

  function AvatarPage() {
    var messagesState = useState([]);
    var messages = messagesState[0];
    var setMessages = messagesState[1];

    var statusState = useState("idle");
    var status = statusState[0];
    var setStatus = statusState[1];

    var connectedState = useState(false);
    var connected = connectedState[0];
    var setConnected = connectedState[1];

    var mutedState = useState(false);
    var muted = mutedState[0];
    var setMuted = mutedState[1];

    var wsRef = useRef(null);
    var audioPlayerRef = useRef(createAudioPlayer());
    var streamingTextRef = useRef("");

    var connectWebSocket = useCallback(function () {
      if (wsRef.current && wsRef.current.readyState <= 1) return;

      var protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      var wsUrl = protocol + "//" + window.location.host + "/api/plugins/xiaocha-avatar/ws";

      var ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = function () {
        setConnected(true);
        ws.send(JSON.stringify({ type: "ping" }));
      };

      ws.onclose = function () {
        setConnected(false);
        setStatus("idle");
        setTimeout(connectWebSocket, WS_RECONNECT_DELAY);
      };

      ws.onerror = function () {
        setConnected(false);
      };

      ws.onmessage = function (event) {
        var msg;
        try { msg = JSON.parse(event.data); } catch (e) { return; }

        switch (msg.type) {
          case "pong":
            break;

          case "status":
            setStatus(msg.status || "idle");
            if (msg.status === "thinking") {
              streamingTextRef.current = "";
            }
            break;

          case "text.delta":
            streamingTextRef.current += msg.content;
            setMessages(function (prev) {
              var last = prev[prev.length - 1];
              if (last && last.role === "assistant" && last.streaming) {
                var updated = prev.slice(0, -1);
                updated.push({
                  role: "assistant",
                  content: streamingTextRef.current,
                  streaming: true,
                });
                return updated;
              }
              return prev.concat([{
                role: "assistant",
                content: streamingTextRef.current,
                streaming: true,
              }]);
            });
            break;

          case "text.done":
            streamingTextRef.current = "";
            setMessages(function (prev) {
              var last = prev[prev.length - 1];
              if (last && last.role === "assistant" && last.streaming) {
                var updated = prev.slice(0, -1);
                updated.push({
                  role: "assistant",
                  content: msg.content,
                  streaming: false,
                });
                return updated;
              }
              return prev.concat([{
                role: "assistant",
                content: msg.content,
                streaming: false,
              }]);
            });
            break;

          case "audio":
            audioPlayerRef.current.enqueue(msg.data);
            break;

          case "error":
          case "tts_error":
            setMessages(function (prev) {
              return prev.concat([{
                role: "system",
                content: msg.message || "An error occurred",
              }]);
            });
            break;
        }
      };
    }, []);

    useEffect(function () {
      connectWebSocket();
      return function () {
        if (wsRef.current) {
          wsRef.current.close();
        }
      };
    }, []);

    function handleSend(text) {
      if (!wsRef.current || wsRef.current.readyState !== 1) return;

      setMessages(function (prev) {
        return prev.concat([{ role: "user", content: text }]);
      });

      wsRef.current.send(JSON.stringify({
        type: "chat",
        text: text,
        session_id: SESSION_ID,
      }));
    }

    function handleToggleMute() {
      var newMuted = !muted;
      setMuted(newMuted);
      audioPlayerRef.current.setMuted(newMuted);
    }

    return React.createElement("div", { className: "xiaocha-container" },
      React.createElement(AvatarPanel, { status: status }),
      React.createElement(ChatPanel, {
        messages: messages,
        onSend: handleSend,
        connected: connected,
        status: status,
        muted: muted,
        onToggleMute: handleToggleMute,
      })
    );
  }

  // -------------------------------------------------------------------
  // Register plugin
  // -------------------------------------------------------------------

  window.__HERMES_PLUGINS__.register("xiaocha-avatar", AvatarPage);
})();
