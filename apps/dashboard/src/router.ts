import { useCallback, useEffect, useState } from "react";

function currentPath(): string {
  return window.location.hash.replace(/^#\/?/, "");
}

/** Minimal hash router: GitHub Pages cannot rewrite URLs, so routes live after the "#". */
export function useHashPath(): [string, (path: string) => void] {
  const [path, setPath] = useState(currentPath);
  useEffect(() => {
    const sync = () => {
      setPath(currentPath());
      window.scrollTo?.(0, 0);
    };
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const navigate = useCallback((next: string) => {
    window.location.hash = `/${next.replace(/^\/+/, "")}`;
  }, []);
  return [path, navigate];
}

export function href(path: string): string {
  return `#/${path.replace(/^\/+/, "")}`;
}
