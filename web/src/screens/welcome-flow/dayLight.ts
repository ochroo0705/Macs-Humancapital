// The page background's clock (minutes after midnight). WelcomePage sets it from how far the whole page is scrolled, from
// the first stop (dawn) at the top to the last (dusk) at the bottom; the background listens and changes its colour and its
// beam of light to match. With reduced motion it rests at dawn.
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
