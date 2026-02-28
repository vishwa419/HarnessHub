export function getBackendBase(backendUrlEl) {
  const fromInput = (backendUrlEl?.value || "").trim();
  if (fromInput) return fromInput;
  const host = globalThis?.window?.location?.hostname || "127.0.0.1";
  return `http://${host}:8000`;
}

export function getAuthToken(authTokenEl) {
  return (authTokenEl?.value || "").trim();
}

export function getRequestContext(backendUrlEl = null, authTokenEl = null) {
  return {
    base: getBackendBase(backendUrlEl),
    token: getAuthToken(authTokenEl),
  };
}

