"use client";

import { Loader2 } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import {
  SettingsStatus,
  settingsRowClass,
} from "@/components/settings/primitives";
import { m } from "@/lib/paraglide/messages";

interface ProviderConnectionConfigProps {
  loading: boolean;
  configured: boolean;
  summary: ReactNode;
  actionLabel: string;
  actionDestructive?: boolean;
  actionBusy?: boolean;
  onAction: () => void;
  children: ReactNode;
}

export function ProviderConnectionConfig({
  loading,
  configured,
  summary,
  actionLabel,
  actionDestructive = false,
  actionBusy = false,
  onAction,
  children,
}: ProviderConnectionConfigProps) {
  if (loading) {
    return <Loader2 className="size-4 animate-spin text-muted-foreground" />;
  }

  if (!configured) return children;

  return (
    <div className={settingsRowClass}>
      <div className="flex min-w-0 items-center gap-1.5 text-xs">
        <SettingsStatus tone="success" className="shrink-0">
          {m.provider_routing_configured()}
        </SettingsStatus>
        <span className="truncate font-mono text-muted-foreground">
          {summary}
        </span>
      </div>
      <Button
        variant="ghost"
        size="sm"
        className={
          actionDestructive
            ? "shrink-0 px-2 text-muted-foreground hover:text-destructive"
            : "shrink-0 px-2 text-muted-foreground"
        }
        onClick={onAction}
        disabled={actionBusy}
      >
        {actionBusy ? (
          <Loader2 className="size-3.5 animate-spin" />
        ) : (
          actionLabel
        )}
      </Button>
    </div>
  );
}
