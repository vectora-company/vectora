"use client";

/**
 * Botões "Continuar com GitHub/Google" — login smart da conta Vectora.
 *
 * O mesmo botão entra numa conta existente ou cadastra, sem o usuário
 * escolher o fluxo. Só aparecem provedores que o backend confirma como
 * configurados (`GET /auth/oauth/providers`); se a consulta falhar, os
 * botões somem e o login por e-mail e senha segue intacto.
 *
 * Ao clicar, o backend inicia o fluxo e devolve a URL de autorização,
 * aberta no navegador do sistema (Electron) ou numa aba nova (web). A
 * conclusão é detectada por polling curto, com cancelamento e tempo
 * limite — fechar o navegador no meio nunca prende o usuário na tela.
 */

import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";

import { m } from "@/lib/paraglide/messages";
import type { AuthUser } from "@/lib/types/auth";

export type OAuthProvider = "github" | "google";

const POLL_INTERVAL_MS = 2000;

function GitHubIcon({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="currentColor"
      aria-hidden="true"
      className={className}
    >
      <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.55v-2.15c-3.2.7-3.87-1.36-3.87-1.36-.52-1.33-1.28-1.68-1.28-1.68-1.04-.71.08-.7.08-.7 1.15.08 1.76 1.19 1.76 1.19 1.03 1.76 2.69 1.25 3.35.96.1-.75.4-1.25.72-1.54-2.55-.29-5.23-1.28-5.23-5.68 0-1.26.45-2.28 1.19-3.09-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11.1 11.1 0 0 1 5.8 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.81 1.19 1.83 1.19 3.09 0 4.41-2.69 5.38-5.25 1.27.41.36.78 1.06 0 .76-.01 1.37-.01 1.56 0 .3.21.67.8.55A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z" />
    </svg>
  );
}

function GoogleIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className={className}>
      <path
        fill="#4285F4"
        d="M23.5 12.27c0-.85-.08-1.66-.22-2.45H12v4.64h6.45a5.52 5.52 0 0 1-2.4 3.58v2.97h3.88c2.27-2.09 3.57-5.17 3.57-8.74Z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.96-1.07 7.94-2.91l-3.88-2.97c-1.08.72-2.45 1.15-4.06 1.15-3.12 0-5.77-2.11-6.71-4.96H1.28v3.07A12 12 0 0 0 12 24Z"
      />
      <path
        fill="#FBBC05"
        d="M5.29 14.31a7.2 7.2 0 0 1 0-4.62V6.62H1.28a12 12 0 0 0 0 10.76l4.01-3.07Z"
      />
      <path
        fill="#EA4335"
        d="M12 4.73c1.76 0 3.35.61 4.6 1.8l3.42-3.42A11.98 11.98 0 0 0 12 0 12 12 0 0 0 1.28 6.62l4.01 3.07C6.23 6.84 8.88 4.73 12 4.73Z"
      />
    </svg>
  );
}

const PROVIDER_LABELS: Record<OAuthProvider, () => string> = {
  github: m.auth_oauth_github,
  google: m.auth_oauth_google,
};

const PROVIDER_ICONS: Record<
  OAuthProvider,
  ({ className }: { className?: string }) => React.ReactElement
> = {
  github: GitHubIcon,
  google: GoogleIcon,
};

/** Traduz o código de erro do fluxo para a mensagem da tela. */
function oauthErrorMessage(code: string | undefined): string {
  switch (code) {
    case "authorization_denied":
      return m.auth_oauth_error_denied();
    case "email_not_verified":
      return m.auth_oauth_error_email_not_verified();
    case "email_unavailable":
      return m.auth_oauth_error_email_unavailable();
    case "account_link_requires_verification":
      return m.auth_oauth_error_link_verification();
    case "account_not_invited":
      return m.auth_oauth_error_not_invited();
    case "provider_not_configured":
    case "provider_not_supported":
      return m.auth_oauth_error_not_configured();
    case "rate_limited":
      return m.auth_oauth_error_rate_limited();
    case "provider_unavailable":
    case "provider_profile_failed":
    case "token_exchange_failed":
    case "invalid_id_token":
    case "account_unavailable":
      return m.auth_oauth_error_unavailable();
    default:
      return m.auth_oauth_error_generic();
  }
}

interface OAuthButtonsProps {
  /** Chamado com o usuário já autenticado (cookies gravados pelo backend). */
  onSuccess: (user: AuthUser) => void;
  /** Convite da tela de criar conta, quando houver. */
  inviteToken?: string;
  /** Desabilita os botões (ex.: envio do formulário em andamento). */
  disabled?: boolean;
}

export function OAuthButtons({
  onSuccess,
  inviteToken,
  disabled = false,
}: OAuthButtonsProps) {
  const [providers, setProviders] = useState<OAuthProvider[] | null>(null);
  const [pending, setPending] = useState<OAuthProvider | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Geração do fluxo: cancelar, trocar de provedor ou desmontar invalida
  // o polling em andamento sem precisar abortar cada fetch.
  const flowRef = useRef(0);

  useEffect(() => {
    let cancelled = false;
    fetch("/auth/oauth/providers", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : { providers: [] }))
      .then((d: { providers?: unknown }) => {
        if (cancelled) return;
        const list = Array.isArray(d.providers) ? d.providers : [];
        setProviders(
          list.filter(
            (p): p is OAuthProvider => p === "github" || p === "google",
          ),
        );
      })
      .catch(() => {
        // Provedores indisponíveis: botões ocultos, e-mail/senha intactos.
        if (!cancelled) setProviders([]);
      });
    return () => {
      cancelled = true;
      flowRef.current += 1;
    };
  }, []);

  async function handleClick(provider: OAuthProvider) {
    const flow = ++flowRef.current;
    setError(null);
    setPending(provider);

    const desktop =
      typeof window !== "undefined" && !!window.vectora?.openExternal;
    // Na web, a aba precisa nascer no gesto do clique para não cair no
    // bloqueador de pop-ups; ela navega quando a URL chega.
    const popup = desktop ? null : window.open("", "_blank");
    if (popup) popup.opener = null;

    try {
      const startRes = await fetch(`/auth/oauth/${provider}/start`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(inviteToken ? { invite_token: inviteToken } : {}),
      });
      const start = (await startRes.json().catch(() => ({}))) as {
        state?: string;
        authorizationUrl?: string;
        expiresIn?: number;
        error?: string;
      };
      if (flow !== flowRef.current) {
        popup?.close();
        return;
      }
      if (!startRes.ok || !start.state || !start.authorizationUrl) {
        popup?.close();
        setError(oauthErrorMessage(start.error));
        return;
      }

      if (desktop && window.vectora?.openExternal) {
        await window.vectora.openExternal(start.authorizationUrl);
      } else if (popup) {
        popup.location.href = start.authorizationUrl;
      } else {
        window.open(start.authorizationUrl, "_blank", "noopener,noreferrer");
      }

      const deadline = Date.now() + Math.max(30, start.expiresIn ?? 300) * 1000;
      while (flow === flowRef.current) {
        if (Date.now() >= deadline) {
          setError(m.auth_oauth_timeout());
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS));
        if (flow !== flowRef.current) return;

        let resultRes: Response;
        try {
          resultRes = await fetch(
            `/auth/oauth/${provider}/result/${encodeURIComponent(start.state)}`,
            {
              method: "POST",
              credentials: "include",
              headers: { "Content-Type": "application/json" },
              body: "{}",
            },
          );
        } catch {
          // Falha transitória de rede: continua até o tempo limite.
          continue;
        }
        if (resultRes.status === 202) continue;
        const result = (await resultRes.json().catch(() => ({}))) as {
          user?: AuthUser;
          error?: string;
        };
        if (flow !== flowRef.current) return;
        if (resultRes.ok && result.user) {
          popup?.close();
          onSuccess(result.user);
          return;
        }
        // 502 é transitório no backend; o resto é terminal.
        if (resultRes.status === 502) continue;
        popup?.close();
        setError(oauthErrorMessage(result.error));
        return;
      }
    } catch {
      popup?.close();
      if (flow === flowRef.current) {
        setError(m.auth_oauth_error_unavailable());
      }
    } finally {
      if (flow === flowRef.current) setPending(null);
    }
  }

  function handleCancel() {
    flowRef.current += 1;
    setPending(null);
    setError(null);
  }

  if (!providers || providers.length === 0) return null;

  return (
    <div className="space-y-3">
      <div className="space-y-2">
        {providers.map((provider) => {
          const Icon = PROVIDER_ICONS[provider];
          const isPending = pending === provider;
          return (
            <button
              key={provider}
              type="button"
              onClick={() => void handleClick(provider)}
              disabled={disabled || pending !== null}
              className="flex w-full items-center justify-center gap-2.5 rounded-md border border-border px-4 py-2.5 text-sm font-medium text-foreground hover:bg-muted disabled:opacity-60 transition-colors"
            >
              {isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Icon className="h-4 w-4" />
              )}
              {PROVIDER_LABELS[provider]()}
            </button>
          );
        })}
      </div>

      {pending && (
        <p className="flex items-center justify-center gap-2 text-xs text-muted-foreground">
          {m.auth_oauth_waiting()}
          <button
            type="button"
            onClick={handleCancel}
            className="text-primary hover:underline"
          >
            {m.auth_oauth_cancel()}
          </button>
        </p>
      )}

      {error && (
        <p className="text-sm text-destructive bg-destructive/10 rounded-md px-3 py-2">
          {error}
        </p>
      )}

      <div className="flex items-center gap-3">
        <div className="h-px flex-1 bg-border" />
        <span className="text-xs text-muted-foreground">
          {m.auth_oauth_divider()}
        </span>
        <div className="h-px flex-1 bg-border" />
      </div>
    </div>
  );
}
