import { useCallback, useEffect, useState } from "react";
import { get, messageOf } from "./api";

interface State<T> {
  path: string;
  data?: T;
  error?: string;
}

/** Lit une adresse de l'API. Pendant un changement d'adresse, garde les données précédentes. */
export function useApi<T>(path: string) {
  const [state, setState] = useState<State<T>>();
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    get<T>(path, controller.signal)
      .then((data) => setState({ path, data }))
      .catch((error) => {
        if (!controller.signal.aborted) {
          setState((last) => ({ path, data: last?.data, error: messageOf(error) }));
        }
      });
    return () => controller.abort();
  }, [path, version]);

  const reload = useCallback(() => setVersion((last) => last + 1), []);
  return { data: state?.data, error: state?.error, loading: state?.path !== path, reload };
}
