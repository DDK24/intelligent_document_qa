import { useCallback, useEffect, useState } from "react";

function current(): string {
  const raw = window.location.hash.replace(/^#/, "");
  return raw || "/dashboard";
}

/** 极简 hash 路由：不引入额外依赖。 */
export function useHashRoute(): [string, (path: string) => void] {
  const [path, setPath] = useState<string>(current());
  useEffect(() => {
    const onChange = () => setPath(current());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const navigate = useCallback((next: string) => {
    window.location.hash = next;
  }, []);
  return [path, navigate];
}
