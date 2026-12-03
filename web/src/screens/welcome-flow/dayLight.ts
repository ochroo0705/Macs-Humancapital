// The story's clock, shared with the page background. The journey sets it (minutes after midnight) as the chip moves
// along the rail; the background listens and changes its colour and its beam of light to match. Outside the journey it
// rests at the first stop (dawn) until the journey has been scrolled, and at the last stop (dusk) once it has passed.
export const STOPS = [520, 735, 900, 1050] as const;

type Listener = (minutes: number) => void;

let current: number = STOPS[0];
const listeners = new Set<Listener>();

export const dayLight = {
  get(): number {
    return current;
  },
  set(minutes: number): void {
    current = minutes;
    listeners.forEach((listener) => listener(minutes));
  },
  subscribe(listener: Listener): () => void {
    listeners.add(listener);
    listener(current);
    return () => {
      listeners.delete(listener);
    };
  },
};
