interface Props {
  text: string;
  visible: boolean;
}

export default function ChatBubble({ text, visible }: Props) {
  if (!visible || !text) return null;

  const truncated = text.length > 120 ? text.slice(0, 117) + "..." : text;

  return (
    <div className="xiaocha-bubble">
      <div className="xiaocha-bubble-content">{truncated}</div>
      <div className="xiaocha-bubble-arrow" />
    </div>
  );
}
