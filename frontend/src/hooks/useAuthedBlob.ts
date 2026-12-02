import { useEffect, useState } from "react";

/**
 * Fetches a protected binary resource and exposes it as an object URL.
 * Needed because <img src> cannot carry an Authorization header.
 */
export function useAuthedBlob(loader: (() => Promise<Blob>) | null) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!loader) {
      setUrl(null);
      return;
    }
    let revoked = false;
    let objectUrl: string | null = null;

    loader()
      .then((blob) => {
        if (revoked) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
        setError(null);
      })
      .catch((cause) => {
        if (revoked) return;
        setError(cause instanceof Error ? cause.message : "Could not load file");
      });

    return () => {
      revoked = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loader]);

  return { url, error };
}
