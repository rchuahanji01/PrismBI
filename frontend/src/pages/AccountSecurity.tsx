import { useState, type FormEvent } from "react";
import { api } from "@/services/api";
import { useAuth } from "@/hooks/useAuth";
import type { LoginResponse, User } from "@/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiError } from "@/lib/utils";

export function AccountSecurity() {
  const { user, applySession, updateUser } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [code, setCode] = useState("");
  const [mfaPassword, setMfaPassword] = useState("");
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const attempt = async (action: () => Promise<void>, success: string) => {
    setMessage(null);
    try {
      await action();
      setMessage({ ok: true, text: success });
    } catch (err) {
      setMessage({ ok: false, text: apiError(err, "Request failed") });
    }
  };

  const changePassword = (e: FormEvent) => {
    e.preventDefault();
    attempt(async () => {
      const res = await api.post<LoginResponse>("/auth/change-password", {
        current_password: current,
        new_password: next,
      });
      applySession(res.data);
      setCurrent("");
      setNext("");
    }, "Password changed. Other sessions have been signed out.");
  };

  const startMfa = () =>
    attempt(async () => {
      setSetup((await api.post<{ secret: string; otpauth_uri: string }>("/auth/mfa/setup")).data);
    }, "Add the key to your authenticator app, then enter the code it shows.");

  const enableMfa = (e: FormEvent) => {
    e.preventDefault();
    attempt(async () => {
      updateUser((await api.post<User>("/auth/mfa/enable", { code })).data);
      setSetup(null);
      setCode("");
    }, "Multi-factor authentication is on.");
  };

  const disableMfa = (e: FormEvent) => {
    e.preventDefault();
    attempt(async () => {
      updateUser((await api.post<User>("/auth/mfa/disable", { password: mfaPassword, code })).data);
      setCode("");
      setMfaPassword("");
    }, "Multi-factor authentication is off.");
  };

  return (
    <div className="space-y-4">
      {message && (
        <div role="status" className={message.ok ? "text-xs text-emerald-600" : "text-xs text-destructive"}>
          {message.text}
        </div>
      )}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Change Password</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={changePassword} className="space-y-2">
              <Input type="password" autoComplete="current-password" placeholder="Current password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
              <Input type="password" autoComplete="new-password" placeholder="New password (12+, mixed case, digit, symbol)" minLength={12} value={next} onChange={(e) => setNext(e.target.value)} required />
              <Button type="submit" size="sm">Change password</Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Multi-Factor Authentication</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {user?.mfa_enabled ? (
              <form onSubmit={disableMfa} className="space-y-2">
                <p>Enabled. To turn it off, confirm your password and a current code.</p>
                <Input type="password" autoComplete="current-password" placeholder="Password" value={mfaPassword} onChange={(e) => setMfaPassword(e.target.value)} required />
                <Input inputMode="numeric" maxLength={6} placeholder="Code" value={code} onChange={(e) => setCode(e.target.value)} required />
                <Button type="submit" size="sm" variant="outline">Disable MFA</Button>
              </form>
            ) : setup ? (
              <form onSubmit={enableMfa} className="space-y-2">
                <p>Setup key (time based): <code className="font-mono break-all select-all">{setup.secret}</code></p>
                <p><a className="underline" href={setup.otpauth_uri}>Open in an authenticator app on this device</a></p>
                <Input inputMode="numeric" maxLength={6} placeholder="6-digit code" value={code} onChange={(e) => setCode(e.target.value)} required />
                <Button type="submit" size="sm">Enable MFA</Button>
              </form>
            ) : (
              <>
                <p>Not enabled. Use any TOTP authenticator app.</p>
                <Button size="sm" onClick={startMfa}>Set up MFA</Button>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
