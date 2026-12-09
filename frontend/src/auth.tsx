import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

const DEMO_TOKEN = "atlas-demo-access-token";
let accessToken: string | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

function updateAccessToken(token: string | null) {
  accessToken = token;
}

type AuthContextValue = {
  isAuthenticated: boolean;
  signIn: () => void;
  signOut: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState(getAccessToken);

  const signIn = useCallback(() => {
    updateAccessToken(DEMO_TOKEN);
    setToken(DEMO_TOKEN);
  }, []);

  const signOut = useCallback(() => {
    updateAccessToken(null);
    setToken(null);
  }, []);

  const value = useMemo(
    () => ({ isAuthenticated: Boolean(token), signIn, signOut }),
    [signIn, signOut, token],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const auth = useContext(AuthContext);
  if (!auth) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return auth;
}
