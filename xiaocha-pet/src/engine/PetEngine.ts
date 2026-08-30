export type PetState = "idle" | "walking" | "thinking" | "speaking" | "dragging";

export interface PetPosition {
  x: number;
  y: number;
}

interface EngineCallbacks {
  onPositionChange: (pos: PetPosition) => void;
  onStateChange: (state: PetState) => void;
  onDirectionChange: (facingRight: boolean) => void;
}

const SPEED = 1.2;
const CHAR_WIDTH = 120;
const CHAR_HEIGHT = 160;

export function createPetEngine(callbacks: EngineCallbacks) {
  let state: PetState = "idle";
  let x = window.innerWidth / 2 - CHAR_WIDTH / 2;
  let y = window.innerHeight - CHAR_HEIGHT - 40;
  let dx = 0;
  let dy = 0;
  let facingRight = true;
  let stateTimer = 0;
  let stateDuration = randomBetween(3000, 8000);
  let animId = 0;
  let lastTime = 0;
  let paused = false;

  function randomBetween(min: number, max: number): number {
    return min + Math.random() * (max - min);
  }

  function switchToIdle() {
    state = "idle";
    dx = 0;
    dy = 0;
    stateTimer = 0;
    stateDuration = randomBetween(3000, 8000);
    callbacks.onStateChange("idle");
  }

  function switchToWalking() {
    state = "walking";
    const angle = Math.random() * Math.PI * 2;
    dx = Math.cos(angle) * SPEED;
    dy = Math.sin(angle) * SPEED * 0.3;
    facingRight = dx > 0;
    callbacks.onDirectionChange(facingRight);
    stateTimer = 0;
    stateDuration = randomBetween(2000, 5000);
    callbacks.onStateChange("walking");
  }

  function clampPosition() {
    const maxX = window.innerWidth - CHAR_WIDTH;
    const maxY = window.innerHeight - CHAR_HEIGHT;
    if (x < 0) { x = 0; dx = Math.abs(dx); facingRight = true; callbacks.onDirectionChange(true); }
    if (x > maxX) { x = maxX; dx = -Math.abs(dx); facingRight = false; callbacks.onDirectionChange(false); }
    if (y < 100) { y = 100; dy = Math.abs(dy); }
    if (y > maxY) { y = maxY; dy = -Math.abs(dy); }
  }

  function tick(time: number) {
    if (lastTime === 0) lastTime = time;
    const dt = time - lastTime;
    lastTime = time;

    if (paused || state === "dragging" || state === "thinking" || state === "speaking") {
      animId = requestAnimationFrame(tick);
      return;
    }

    stateTimer += dt;

    if (state === "walking") {
      x += dx;
      y += dy;
      clampPosition();
      callbacks.onPositionChange({ x, y });
    }

    if (stateTimer >= stateDuration) {
      if (state === "idle") {
        switchToWalking();
      } else {
        switchToIdle();
      }
    }

    animId = requestAnimationFrame(tick);
  }

  return {
    start() {
      switchToIdle();
      callbacks.onPositionChange({ x, y });
      animId = requestAnimationFrame(tick);
    },

    stop() {
      cancelAnimationFrame(animId);
    },

    pause() { paused = true; },
    resume() { paused = false; },

    setPosition(newX: number, newY: number) {
      x = newX;
      y = newY;
      callbacks.onPositionChange({ x, y });
    },

    setState(newState: PetState) {
      state = newState;
      stateTimer = 0;
      if (newState === "idle") {
        dx = 0;
        dy = 0;
      }
      callbacks.onStateChange(newState);
    },

    getPosition(): PetPosition {
      return { x, y };
    },

    getState(): PetState {
      return state;
    },
  };
}
