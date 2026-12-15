import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// A tiny in-memory Storage so tests behave the same on every Node/jsdom combination
// (newer Node ships its own experimental localStorage that can shadow jsdom's).
class MemoryStorage implements Storage {
  private data = new Map<string, string>();
  get length(): number {
    return this.data.size;
  }
  clear(): void {
    this.data.clear();
  }
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  key(index: number): string | null {
    return Array.from(this.data.keys())[index] ?? null;
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
  setItem(key: string, value: string): void {
    this.data.set(key, String(value));
  }
  [name: string]: unknown;
}

Object.defineProperty(window, "localStorage", { value: new MemoryStorage(), configurable: true });
window.scrollTo = () => undefined; // jsdom does not implement it

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  window.location.hash = "";
});
