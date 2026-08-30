import type { PetState } from "../engine/PetEngine";

interface Props {
  state: PetState;
  facingRight: boolean;
}

export default function PetCharacter({ state, facingRight }: Props) {
  const cls = `xiaocha-character xiaocha-${state}`;
  const flip = facingRight ? "" : " xiaocha-flip";

  return (
    <div className={cls + flip}>
      <svg
        viewBox="0 0 200 280"
        xmlns="http://www.w3.org/2000/svg"
        className="xiaocha-svg"
      >
        {/* Hair back */}
        <ellipse cx="100" cy="95" rx="72" ry="78" fill="#2d5016" className="xiaocha-hair-back" />

        {/* Twin tails */}
        <path d="M32 85 Q15 130 25 180 Q30 195 38 185 Q45 150 42 110 Z" fill="#3a6b1e" className="xiaocha-tail-left" />
        <path d="M168 85 Q185 130 175 180 Q170 195 162 185 Q155 150 158 110 Z" fill="#3a6b1e" className="xiaocha-tail-right" />

        {/* Neck */}
        <rect x="88" y="148" width="24" height="18" rx="6" fill="#fce4d6" />

        {/* Body */}
        <path d="M50 165 Q55 155 88 160 L112 160 Q145 155 150 165 L155 210 Q150 220 100 225 Q50 220 45 210 Z" fill="#7ecb5a" className="xiaocha-body" />
        <path d="M88 160 L100 178 L112 160" fill="none" stroke="#fff" strokeWidth="2" opacity="0.7" />

        {/* Face */}
        <ellipse cx="100" cy="100" rx="55" ry="58" fill="#fce4d6" className="xiaocha-face" />

        {/* Bangs */}
        <path d="M45 80 Q50 45 75 35 Q90 28 100 30 Q110 28 125 35 Q150 45 155 80 Q145 65 130 60 Q115 55 100 58 Q85 55 70 60 Q55 65 45 80 Z" fill="#3a6b1e" className="xiaocha-bangs" />
        <path d="M48 82 Q42 100 44 125 Q46 130 50 120 Q52 100 50 85 Z" fill="#3a6b1e" />
        <path d="M152 82 Q158 100 156 125 Q154 130 150 120 Q148 100 150 85 Z" fill="#3a6b1e" />

        {/* Eyes */}
        <g className="xiaocha-eyes">
          <ellipse cx="78" cy="102" rx="10" ry="12" fill="#2d5016" className="xiaocha-eye-left" />
          <ellipse cx="80" cy="99" rx="4" ry="5" fill="#fff" opacity="0.8" />
          <ellipse cx="122" cy="102" rx="10" ry="12" fill="#2d5016" className="xiaocha-eye-right" />
          <ellipse cx="124" cy="99" rx="4" ry="5" fill="#fff" opacity="0.8" />
          <rect x="66" y="98" width="24" height="4" rx="2" fill="#fce4d6" className="xiaocha-blink-left" />
          <rect x="110" y="98" width="24" height="4" rx="2" fill="#fce4d6" className="xiaocha-blink-right" />
        </g>

        {/* Blush */}
        <ellipse cx="65" cy="115" rx="10" ry="5" fill="#f5a0a0" opacity="0.4" />
        <ellipse cx="135" cy="115" rx="10" ry="5" fill="#f5a0a0" opacity="0.4" />

        {/* Mouth */}
        <g className="xiaocha-mouth">
          <path d="M90 122 Q100 130 110 122" fill="none" stroke="#c77" strokeWidth="2" strokeLinecap="round" className="xiaocha-mouth-smile" />
          <ellipse cx="100" cy="124" rx="7" ry="5" fill="#c77" className="xiaocha-mouth-open" />
        </g>

        {/* Thinking indicators */}
        <g className="xiaocha-think-indicators">
          <text x="155" y="55" fontSize="22" fill="#7ecb5a" className="xiaocha-think-q">?</text>
          <circle cx="148" cy="65" r="3" fill="#7ecb5a" opacity="0.5" />
          <circle cx="145" cy="72" r="2" fill="#7ecb5a" opacity="0.3" />
        </g>

        {/* Hair accessory */}
        <circle cx="68" cy="62" r="6" fill="#a8e06a" stroke="#7ecb5a" strokeWidth="1.5" />
        <circle cx="68" cy="62" r="2" fill="#fff" opacity="0.6" />
      </svg>
    </div>
  );
}
